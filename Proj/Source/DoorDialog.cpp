#include "DoorDialog.h"
#include "DoorAudio.h"
#include "DoorRadar.h"
#include <WiFi.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <algorithm>
#include <deque>
#include <math.h>
#include <vector>

DoorDialog doorDialog;

// =========================================================================
// НАСТРОЙКИ (NVS "dialog")
// =========================================================================
static const char DEFAULT_PROMPT[] =
    "Ты вежливый голосовой ассистент умной входной двери. Ты говоришь с человеком, который стоит снаружи у двери. "
    "Ты не можешь открыть дверь, не приглашаешь войти и не сообщаешь, дома ли хозяева. "
    "Твоя задача: узнать, кто пришел и зачем, и принять сообщение для хозяев. "
    "Курьеру предложи оставить посылку у двери. Не выдумывай факты о доме и хозяевах. "
    "Отвечай одним коротким предложением, не длиннее пятнадцати слов. "
    "Не используй markdown, списки, эмодзи и спецсимволы. Числа пиши словами.";
static const char DEFAULT_GREETING[] = "Здравствуйте! Чем могу помочь?";

struct DialogSettings {
    String server;          // http://host:port сервера STT/TTS, пусто = диалог выключен
    String llmUrl;          // Ollama /api/chat; пусто = {server}/device/llm
    String model = "qwen3.5:4b";
    String prompt = DEFAULT_PROMPT;
    String greeting = DEFAULT_GREETING;
    int maxTokens = 80;     // лимит ответа LLM (num_predict)
    float temperature = 0.6f;
    int ctx = 2048;         // num_ctx
    int historyMin = 10;    // история разговора хранится не дольше
    int noSpeechSec = 10;   // гость молчит дольше - засыпаем
    int sleepSec = 60;      // сон после молчания / конца разговора
    int maxTurns = 10;      // ответов за разговор
    int maxPhraseSec = 15;  // предел длины фразы гостя
    bool radar = true;      // начинать разговор, когда радар видит человека
};

static DialogSettings cfg;
static SemaphoreHandle_t mux = NULL; // cfg, журнал, строки состояния: их читает WebServer
// WebServer стартует раньше DoorDialog::begin(): до создания mux блокировка не нужна (задачи еще нет)
static void lock() { if (mux) xSemaphoreTake(mux, portMAX_DELAY); }
static void unlock() { if (mux) xSemaphoreGive(mux); }

// =========================================================================
// СОСТОЯНИЕ И ЖУРНАЛ ДЛЯ ПАНЕЛИ
// =========================================================================
enum DialogState : uint8_t { ST_IDLE, ST_GREETING, ST_LISTENING, ST_THINKING, ST_SPEAKING, ST_SLEEPING };
static const char *STATE_NAMES[] = {"idle", "greeting", "listening", "thinking", "speaking", "sleeping"};

static volatile DialogState state = ST_IDLE;
static volatile bool startReq = false;
static volatile bool stopReq = false;
static volatile uint32_t sleepUntil = 0;
static uint32_t session = 0;
static int turn = 0;
static String source, lastError, endReason; // под mux
static TaskHandle_t task = NULL;

struct LogItem {
    uint32_t ms;
    String kind;  // system | assistant | guest | vad | error
    String text;
    String meta;  // готовые JSON поля: "\"stt_s\":0.4,\"lang\":\"ru\""
};
static std::deque<LogItem> logq;
static const size_t LOG_MAX = 40;

struct HistItem {
    String role;
    String content;
    uint32_t ms;
};
static std::vector<HistItem> history; // только задача диалога
static volatile int historyCount = 0;   // для /dialog/status (вектор читать из WebServer нельзя)
static const size_t HISTORY_MAX = 20;

static String jsonEscape(const String &s) {
    String o;
    o.reserve(s.length() + 8);
    for (size_t i = 0; i < s.length(); i++) {
        char c = s[i];
        switch (c) {
            case '"': o += "\\\""; break;
            case '\\': o += "\\\\"; break;
            case '\n': o += "\\n"; break;
            case '\r': o += "\\r"; break;
            case '\t': o += "\\t"; break;
            default:
                if ((uint8_t)c < 0x20) {
                    char b[8];
                    snprintf(b, sizeof(b), "\\u%04x", (uint8_t)c);
                    o += b;
                } else {
                    o += c;
                }
        }
    }
    return o;
}

static void appendUtf8(String &o, uint32_t cp) {
    if (cp < 0x80) { o += (char)cp; }
    else if (cp < 0x800) { o += (char)(0xC0 | (cp >> 6)); o += (char)(0x80 | (cp & 0x3F)); }
    else if (cp < 0x10000) { o += (char)(0xE0 | (cp >> 12)); o += (char)(0x80 | ((cp >> 6) & 0x3F)); o += (char)(0x80 | (cp & 0x3F)); }
    else { o += (char)(0xF0 | (cp >> 18)); o += (char)(0x80 | ((cp >> 12) & 0x3F)); o += (char)(0x80 | ((cp >> 6) & 0x3F)); o += (char)(0x80 | (cp & 0x3F)); }
}

// Значение строкового поля "key" в JSON (первое после позиции from). Без полноценного парсера:
// ответы STT и Ollama плоские, нужные поля уникальны
static bool jsonString(const String &js, const char *key, String &out, int from = 0) {
    String pat = String("\"") + key + "\":";
    int p = js.indexOf(pat, from);
    if (p < 0) return false;
    p += pat.length();
    while (p < (int)js.length() && js[p] == ' ') p++;
    if (p >= (int)js.length() || js[p] != '"') return false;
    p++;
    out = "";
    while (p < (int)js.length()) {
        char c = js[p++];
        if (c == '"') return true;
        if (c != '\\') { out += c; continue; }
        if (p >= (int)js.length()) break;
        char e = js[p++];
        switch (e) {
            case 'n': out += '\n'; break;
            case 'r': out += '\r'; break;
            case 't': out += '\t'; break;
            case 'b': out += '\b'; break;
            case 'f': out += '\f'; break;
            case 'u': {
                if (p + 4 > (int)js.length()) return false;
                uint32_t cp = strtoul(js.substring(p, p + 4).c_str(), NULL, 16);
                p += 4;
                // суррогатная пара (эмодзи)
                if (cp >= 0xD800 && cp < 0xDC00 && p + 6 <= (int)js.length() && js[p] == '\\' && js[p + 1] == 'u') {
                    uint32_t lo = strtoul(js.substring(p + 2, p + 6).c_str(), NULL, 16);
                    if (lo >= 0xDC00 && lo < 0xE000) {
                        cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
                        p += 6;
                    }
                }
                appendUtf8(out, cp);
                break;
            }
            default: out += e; // \" \\ \/
        }
    }
    return false;
}

static float jsonNumber(const String &js, const char *key, float def = 0) {
    String pat = String("\"") + key + "\":";
    int p = js.indexOf(pat);
    if (p < 0) return def;
    return js.substring(p + pat.length()).toFloat();
}

static String num(float v, int digits = 2) { return String(v, digits); }

static void addLog(const char *kind, const String &text, const String &meta = "") {
    Serial.printf("[DIALOG] %s: %s %s\n", kind, text.c_str(), meta.c_str());
    lock();
    logq.push_back({millis(), kind, text, meta});
    while (logq.size() > LOG_MAX) logq.pop_front();
    unlock();
}

static void setError(const String &e) {
    lock();
    lastError = e;
    unlock();
    addLog("error", e);
}

static void setState(DialogState s) { state = s; }

// =========================================================================
// ШАГИ ДИАЛОГА
// =========================================================================
static bool parseServer(const String &url, String &host, uint16_t &port) {
    if (!url.startsWith("http://")) return false;
    String hp = url.substring(7);
    int slash = hp.indexOf('/');
    if (slash >= 0) hp = hp.substring(0, slash);
    int colon = hp.indexOf(':');
    host = colon >= 0 ? hp.substring(0, colon) : hp;
    port = colon >= 0 ? hp.substring(colon + 1).toInt() : 80;
    return host.length() > 0 && port > 0;
}

// Текст -> TTS -> динамик, ждем конца воспроизведения. llmS > 0 попадает в журнал
static bool say(const DialogSettings &c, const String &text, const String &lang, bool truncated, float llmS) {
    setState(ST_SPEAKING);
    HTTPClient http;
    http.setConnectTimeout(3000);
    http.setTimeout(30000);
    if (!http.begin(c.server + "/device/tts")) { setError("TTS: неверный адрес сервера"); return false; }
    const char *hdrs[] = {"X-TTS-Seconds", "X-Audio-Seconds"};
    http.collectHeaders(hdrs, 2);
    http.addHeader("Content-Type", "application/json");
    String body = "{\"text\":\"" + jsonEscape(text) + "\",\"lang\":\"" + jsonEscape(lang) +
                  "\",\"truncated\":" + (truncated ? "true" : "false") + "}";
    int code = http.POST(body);
    if (code != 200) {
        setError("TTS HTTP " + String(code) + ": " + (code > 0 ? http.getString().substring(0, 160) : http.errorToString(code)));
        http.end();
        return false;
    }
    String meta;
    if (llmS > 0) meta += "\"llm_s\":" + num(llmS) + ",";
    meta += "\"tts_s\":" + http.header("X-TTS-Seconds") + ",\"audio_s\":" + http.header("X-Audio-Seconds");
    addLog("assistant", text, meta);

    // WAV сразу уходит в проигрыватель: звук начинается, пока остаток еще качается
    int left = http.getSize();
    WiFiClient *st = http.getStreamPtr();
    DoorAudio::spkStreamBegin("dialog");
    static uint8_t buf[2048];
    uint32_t lastData = millis();
    while (http.connected() && left != 0 && !stopReq) {
        size_t av = st->available();
        if (av) {
            int n = st->readBytes(buf, min(av, sizeof(buf)));
            DoorAudio::spkStreamWrite(buf, n);
            if (left > 0) left -= n;
            lastData = millis();
        } else if (millis() - lastData > 5000) {
            break;
        } else {
            delay(5);
        }
    }
    DoorAudio::spkStreamEnd();
    http.end();

    while (DoorAudio::spkBusy()) {
        if (stopReq) { DoorAudio::spkStop(); return false; }
        delay(50);
    }
    // DMA динамика (~150 мс) и эхо в прихожей затихают до открытия микрофона
    delay(300);
    return !stopReq;
}

struct SttResult {
    String text, lang, reason, heard;
    String meta;
    float noise = 0; // фон по оценке сервера - подсказка для следующей реплики
};

// Фон прихожей до приветствия: 20-й процентиль RMS кадров по 20 мс, как считает EnergyVAD на сервере.
// Без подсказки сервер оценивает фон по началу потока, и если гость заговорил сразу после
// приветствия, его речь становится "фоном" и фраза пропускается
static float measureNoise() {
    if (!DoorAudio::micOpen()) return 0;
    static int16_t frame[320]; // 20 мс
    uint8_t *p = (uint8_t *)frame;
    std::vector<float> rms;
    size_t have = 0;
    int skip = 10; // первые 200 мс: устанавливается ФВЧ
    uint32_t t0 = millis();
    while (rms.size() < 30 && !stopReq && millis() - t0 < 2000) {
        size_t n = DoorAudio::micRead(p + have, sizeof(frame) - have);
        if (n == 0) {
            if (!DoorAudio::isRecording) break;
            continue;
        }
        have += n;
        if (have < sizeof(frame)) continue;
        have = 0;
        if (skip > 0) { skip--; continue; }
        double e = 0;
        for (int i = 0; i < 320; i++) e += (double)frame[i] * frame[i];
        rms.push_back(sqrtf(e / 320));
    }
    DoorAudio::micClose();
    if (rms.size() < 10) return 0;
    std::sort(rms.begin(), rms.end());
    return rms[rms.size() / 5];
}

// Микрофон -> поток на STT сервер. Сервер отвечает, как только фраза закончилась
// noise - фон (подсказка для VAD), lang - язык разговора: если Whisper "узнает" неподдерживаемый
// язык (русская фраза как польская), сервер распознает фразу заново на этом языке
static bool listen(const DialogSettings &c, float noise, const String &lang, uint32_t waitSec, SttResult &r) {
    setState(ST_LISTENING);
    String host;
    uint16_t port;
    if (!parseServer(c.server, host, port)) { setError("Неверный адрес сервера: " + c.server); return false; }
    WiFiClient cl;
    if (!cl.connect(host.c_str(), port, 3000)) { setError("STT: сервер " + host + ":" + port + " недоступен"); return false; }
    cl.setNoDelay(true);
    cl.print(String("POST /device/stt?no_speech_sec=") + waitSec + "&max_sec=" + c.maxPhraseSec +
             (noise > 0 ? "&noise=" + String(noise, 0) : String()) + (lang.length() ? "&lang=" + lang : String()) + " HTTP/1.1\r\n" +
             "Host: " + host + "\r\nContent-Type: application/octet-stream\r\n" +
             "Transfer-Encoding: chunked\r\n\r\n");
    // Без "Connection: close": сервер отвечает, не дочитав поток. С close он сразу закрыл бы сокет,
    // и следующий кусок звука получил бы RST, а WiFiClient при RST теряет уже принятый ответ.
    // С keep-alive лишние куски сервер просто пропускает, а конец ответа узнаем по Content-Length
    if (!DoorAudio::micOpen()) {
        cl.stop();
        setError("Микрофон занят (идет запись /mic/start)");
        return false;
    }
    static uint8_t buf[2048]; // 64 мс звука
    const uint32_t limitMs = (uint32_t)(waitSec + c.maxPhraseSec + 5) * 1000;
    uint32_t t0 = millis();
    uint32_t sent = 0;
    while (cl.connected() && !cl.available() && !stopReq && millis() - t0 < limitMs) {
        size_t n = DoorAudio::micRead(buf, sizeof(buf));
        if (n == 0) {
            if (!DoorAudio::isRecording) break; // /mic/stop
            continue;
        }
        if (cl.available()) break; // ответ пришел, пока читали микрофон
        char hdr[12];
        int hl = snprintf(hdr, sizeof(hdr), "%x\r\n", (unsigned)n);
        if (cl.write((const uint8_t *)hdr, hl) != (size_t)hl || cl.write(buf, n) != n || cl.write((const uint8_t *)"\r\n", 2) != 2) break;
        sent += n;
    }
    DoorAudio::micClose();
    if (stopReq) { cl.stop(); return false; }
    // Конец потока. Если сервер еще не ответил (лимит времени, /mic/stop), он распознает то, что есть
    cl.write((const uint8_t *)"0\r\n\r\n", 5);

    String resp;
    int bodyLen = -1, headEnd = -1;
    uint32_t tw = millis();
    while (millis() - tw < 30000) {
        int av = cl.available();
        if (av > 0) {
            int n = cl.read(buf, min((size_t)av, sizeof(buf)));
            if (n > 0) resp.concat((const char *)buf, n);
            if (headEnd < 0 && (headEnd = resp.indexOf("\r\n\r\n")) >= 0) {
                String head = resp.substring(0, headEnd);
                head.toLowerCase();
                int cl_ = head.indexOf("content-length:");
                if (cl_ >= 0) bodyLen = head.substring(cl_ + 15).toInt();
            }
            if (headEnd >= 0 && bodyLen >= 0 && (int)resp.length() >= headEnd + 4 + bodyLen) break;
        } else if (!cl.connected()) {
            break;
        } else {
            delay(5);
        }
    }
    cl.stop();
    int sp = resp.indexOf(' ');
    int code = sp > 0 ? resp.substring(sp + 1, sp + 4).toInt() : -1;
    int bodyAt = resp.indexOf("\r\n\r\n");
    String body = bodyAt >= 0 ? resp.substring(bodyAt + 4) : "";
    if (code != 200) {
        setError("STT HTTP " + String(code) + ": " + body.substring(0, 160));
        return false;
    }
    jsonString(body, "text", r.text);
    jsonString(body, "lang", r.lang);
    jsonString(body, "reason", r.reason);
    jsonString(body, "heard", r.heard);
    r.text.trim();
    r.noise = jsonNumber(body, "noise_rms");
    r.meta = "\"reason\":\"" + jsonEscape(r.reason) + "\",\"speech_s\":" + num(jsonNumber(body, "speech_s")) +
             ",\"stt_s\":" + num(jsonNumber(body, "stt_s")) + ",\"noise_rms\":" + num(jsonNumber(body, "noise_rms"), 0) +
             ",\"peak_rms\":" + num(jsonNumber(body, "peak_rms"), 0) + ",\"sent_s\":" + num(sent / 32000.0f, 1);
    if (r.lang.length()) r.meta += ",\"lang\":\"" + jsonEscape(r.lang) + "\"";
    String heardAs;
    if (jsonString(body, "heard_as", heardAs)) r.meta += ",\"heard_as\":\"" + jsonEscape(heardAs) + "\"";
    return true;
}

static void pruneHistory(int historyMin) {
    const uint32_t maxAge = (uint32_t)historyMin * 60000UL;
    uint32_t now = millis();
    while (!history.empty() && now - history.front().ms > maxAge) history.erase(history.begin());
    while (history.size() > HISTORY_MAX) history.erase(history.begin());
    historyCount = history.size();
}

static String langHint(const String &lang) {
    if (lang == "ru") return " Гость говорит на русском языке, отвечай на русском.";
    if (lang == "en") return " Гость говорит на английском языке, отвечай на английском.";
    if (lang == "he") return " Гость говорит на иврите, отвечай на иврите.";
    return " Отвечай на языке гостя, если это русский, английский или иврит, иначе по-русски.";
}

static String chatMsg(const char *role, const String &content) {
    return String("{\"role\":\"") + role + "\",\"content\":\"" + jsonEscape(content) + "\"}";
}

struct LlmResult {
    String text;
    bool truncated = false;
    float seconds = 0;
};

// Запрос к Ollama /api/chat: промпт, история и лимит токенов задает ESP32
static bool askLlm(const DialogSettings &c, const String &text, const String &lang, LlmResult &a) {
    setState(ST_THINKING);
    pruneHistory(c.historyMin);
    String body;
    body.reserve(c.prompt.length() + text.length() + history.size() * 160 + 400);
    body = "{\"model\":\"" + jsonEscape(c.model) + "\",\"stream\":false,\"think\":false,\"keep_alive\":\"60m\"," +
           "\"options\":{\"num_predict\":" + String(c.maxTokens) + ",\"temperature\":" + num(c.temperature) +
           ",\"num_ctx\":" + String(c.ctx) + "},\"messages\":[" + chatMsg("system", c.prompt + langHint(lang));
    for (const HistItem &h : history) body += "," + chatMsg(h.role.c_str(), h.content);
    body += "," + chatMsg("user", text) + "]}";

    String url = c.llmUrl.length() ? c.llmUrl : c.server + "/device/llm";
    HTTPClient http;
    http.setConnectTimeout(3000);
    http.setTimeout(65000); // холодная загрузка модели в Ollama ~25 с
    if (!http.begin(url)) { setError("LLM: неверный адрес " + url); return false; }
    http.addHeader("Content-Type", "application/json");
    uint32_t t0 = millis();
    int code = http.POST(body);
    String resp = code > 0 ? http.getString() : "";
    http.end();
    a.seconds = (millis() - t0) / 1000.0f;
    if (code != 200) {
        setError("LLM HTTP " + String(code) + ": " + (code > 0 ? resp.substring(0, 160) : HTTPClient::errorToString(code)));
        return false;
    }
    int m = resp.indexOf("\"message\"");
    if (m < 0 || !jsonString(resp, "content", a.text, m)) {
        setError("LLM: нет ответа в " + resp.substring(0, 160));
        return false;
    }
    String reason;
    jsonString(resp, "done_reason", reason);
    a.truncated = reason == "length";
    a.text.trim();
    uint32_t now = millis();
    history.push_back({"user", text, now});
    history.push_back({"assistant", a.text, now});
    pruneHistory(c.historyMin);
    return a.text.length() > 0;
}

static void runConversation() {
    lock();
    DialogSettings c = cfg;
    String src = source;
    lastError = "";
    endReason = "";
    unlock();
    if (c.server.isEmpty()) {
        setError("Адрес сервера диалога не задан");
        return;
    }
    session++;
    turn = 0;
    addLog("system", "Разговор #" + String(session) + " начат (" + src + ")");
    setState(ST_GREETING);
    pruneHistory(c.historyMin);

    String reason;
    String lang = "ru"; // язык приветствия, дальше - язык последней реплики гостя
    float noise = measureNoise();
    addLog("system", "Фон микрофона: " + String(noise, 0));
    if (!say(c, c.greeting, "ru", false, 0)) {
        reason = stopReq ? "stopped" : "error";
    }
    while (reason.isEmpty()) {
        if (stopReq) { reason = "stopped"; break; }
        SttResult r;
        // Шум, отброшенный сервером ("не разобрал"), не прерывает ожидание:
        // слушаем снова, пока не выйдут no_speech_s с начала ожидания ответа
        const uint32_t waitStart = millis();
        bool got = false;
        while (true) {
            uint32_t waited = (millis() - waitStart) / 1000;
            uint32_t left = waited < (uint32_t)c.noSpeechSec ? c.noSpeechSec - waited : 0;
            if (left < 1) break;
            r = SttResult();
            if (!listen(c, noise, lang, left, r)) { reason = stopReq ? "stopped" : "error"; break; }
            if (r.noise > 0) noise = r.noise;
            if (r.text.length()) { got = true; break; }
            if (r.reason != "filtered") break; // no_speech: тишина все отведенное время
            addLog("vad", "Не разобрал: " + r.heard, r.meta);
        }
        if (reason.length()) break;
        if (!got) {
            addLog("vad", "Гость не ответил за " + String(c.noSpeechSec) + " с", r.meta);
            reason = "no_speech";
            break;
        }
        if (r.lang.length()) lang = r.lang;
        addLog("guest", r.text, r.meta);
        LlmResult a;
        if (!askLlm(c, r.text, r.lang, a)) { reason = stopReq ? "stopped" : "error"; break; }
        if (stopReq) { reason = "stopped"; break; }
        if (!say(c, a.text, r.lang, a.truncated, a.seconds)) { reason = stopReq ? "stopped" : "error"; break; }
        if (++turn >= c.maxTurns) { reason = "max_turns"; break; }
    }
    DoorAudio::spkStop();
    lock();
    endReason = reason;
    unlock();
    addLog("system", "Разговор #" + String(session) + " завершен: " + reason);
    if (reason == "stopped") {
        stopReq = false;
        setState(ST_IDLE);
    } else {
        sleepUntil = millis() + (uint32_t)c.sleepSec * 1000UL;
        setState(ST_SLEEPING);
        addLog("system", "Сон " + String(c.sleepSec) + " с");
    }
}

static void dialogTask(void *) {
    for (;;) {
        ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(500));
        if (stopReq) {
            stopReq = false;
            if (state == ST_SLEEPING) {
                setState(ST_IDLE);
                addLog("system", "Сон прерван");
            }
        }
        if (state == ST_SLEEPING && (int32_t)(millis() - sleepUntil) >= 0) {
            setState(ST_IDLE);
            lock();
            bool radar = cfg.radar && cfg.server.length();
            unlock();
            // "Начать сначала": человек все еще у двери - снова здороваемся
            if (radar && doorRadar.getLastState()) {
                lock(); source = "радар, после сна"; unlock();
                startReq = true;
            } else {
                addLog("system", "Сон закончился, жду гостя");
            }
        }
        if (startReq && (state == ST_IDLE || state == ST_SLEEPING)) {
            startReq = false;
            runConversation();
        }
    }
}

// =========================================================================
// ПУБЛИЧНЫЙ ИНТЕРФЕЙС
// =========================================================================
static void loadSettings() {
    Preferences p;
    if (!p.begin("dialog", true)) return;
    cfg.server = p.getString("server", "");
    if (cfg.server.isEmpty()) {
        // Прошлые версии: полный адрес запуска диалога на сервере
        String old = p.getString("url", "");
        int path = old.indexOf('/', 7);
        cfg.server = path > 0 ? old.substring(0, path) : old;
    }
    cfg.llmUrl = p.getString("llm_url", "");
    cfg.model = p.getString("model", cfg.model);
    cfg.prompt = p.getString("prompt", cfg.prompt);
    cfg.greeting = p.getString("greeting", cfg.greeting);
    cfg.maxTokens = p.getInt("max_tokens", cfg.maxTokens);
    cfg.temperature = p.getFloat("temp", cfg.temperature);
    cfg.ctx = p.getInt("ctx", cfg.ctx);
    cfg.historyMin = p.getInt("hist_min", cfg.historyMin);
    cfg.noSpeechSec = p.getInt("nospeech_s", cfg.noSpeechSec);
    cfg.sleepSec = p.getInt("sleep_s", cfg.sleepSec);
    cfg.maxTurns = p.getInt("max_turns", cfg.maxTurns);
    cfg.maxPhraseSec = p.getInt("phrase_s", cfg.maxPhraseSec);
    cfg.radar = p.getBool("radar", cfg.radar);
    p.end();
}

void DoorDialog::begin() {
    mux = xSemaphoreCreateMutex();
    loadSettings();
    // Ядро 0 (там Wi-Fi), loop() и проигрыватель на ядре 1. Стек: HTTPClient + строки запроса к LLM
    xTaskCreatePinnedToCore(dialogTask, "Dialog", 16384, NULL, 3, &task, 0);
    Serial.printf("[INFO] DoorDialog::begin | server: %s, radar start: %d\n",
                  cfg.server.length() ? cfg.server.c_str() : "(не задан)", cfg.radar);
}

void DoorDialog::onPresence(bool present) {
    if (!present || !mux) return;
    lock();
    bool ok = cfg.radar && cfg.server.length();
    unlock();
    // Во сне радар не будит: после сна задача сама проверит, есть ли человек
    if (!ok || state != ST_IDLE) return;
    lock(); source = "радар"; unlock();
    startReq = true;
    if (task) xTaskNotifyGive(task);
}

static String configJson() {
    lock();
    String j = "{\"server\":\"" + jsonEscape(cfg.server) + "\",\"llm_url\":\"" + jsonEscape(cfg.llmUrl) +
               "\",\"model\":\"" + jsonEscape(cfg.model) + "\",\"greeting\":\"" + jsonEscape(cfg.greeting) +
               "\",\"prompt\":\"" + jsonEscape(cfg.prompt) + "\",\"max_tokens\":" + cfg.maxTokens +
               ",\"temperature\":" + num(cfg.temperature) + ",\"ctx\":" + cfg.ctx +
               ",\"history_min\":" + cfg.historyMin + ",\"no_speech_s\":" + cfg.noSpeechSec +
               ",\"sleep_s\":" + cfg.sleepSec + ",\"max_turns\":" + cfg.maxTurns +
               ",\"phrase_s\":" + cfg.maxPhraseSec + ",\"radar\":" + (cfg.radar ? "true" : "false") + "}";
    unlock();
    return j;
}

// GET/POST /dialog/config?server=&llm_url=&model=&greeting=&prompt=&max_tokens=&temperature=&ctx=
//   &history_min=&no_speech_s=&sleep_s=&max_turns=&phrase_s=&radar=0|1
void DoorDialog::handleConfig(WebServer& server) {
    server.sendHeader("Access-Control-Allow-Origin", "*");
    if (server.hasArg("server")) {
        String v = server.arg("server");
        v.trim();
        while (v.endsWith("/")) v.remove(v.length() - 1);
        if (v.length() && !v.startsWith("http://")) {
            server.send(400, "application/json", "{\"error\":\"server: адрес должен начинаться с http://\"}");
            return;
        }
    }
    if (server.hasArg("prompt") && server.arg("prompt").length() > 3500) {
        server.send(400, "application/json", "{\"error\":\"prompt: не длиннее 3500 байт\"}");
        return;
    }
    Preferences p;
    p.begin("dialog", false);
    lock();
    auto str = [&](const char *arg, const char *key, String &field) {
        if (!server.hasArg(arg)) return;
        String v = server.arg(arg);
        v.trim();
        field = v;
        p.putString(key, v);
    };
    auto integer = [&](const char *arg, const char *key, int &field, int lo, int hi) {
        if (!server.hasArg(arg)) return;
        field = constrain((int)server.arg(arg).toInt(), lo, hi);
        p.putInt(key, field);
    };
    if (server.hasArg("server")) {
        String v = server.arg("server");
        v.trim();
        while (v.endsWith("/")) v.remove(v.length() - 1);
        cfg.server = v;
        p.putString("server", v);
        p.remove("url");
    }
    str("llm_url", "llm_url", cfg.llmUrl);
    str("model", "model", cfg.model);
    if (server.hasArg("greeting")) { cfg.greeting = server.arg("greeting"); cfg.greeting.trim(); p.putString("greeting", cfg.greeting); }
    if (server.hasArg("prompt")) { cfg.prompt = server.arg("prompt"); cfg.prompt.trim(); p.putString("prompt", cfg.prompt); }
    integer("max_tokens", "max_tokens", cfg.maxTokens, 8, 1024);
    integer("ctx", "ctx", cfg.ctx, 512, 8192);
    integer("history_min", "hist_min", cfg.historyMin, 0, 120);
    integer("no_speech_s", "nospeech_s", cfg.noSpeechSec, 3, 60);
    integer("sleep_s", "sleep_s", cfg.sleepSec, 0, 3600);
    integer("max_turns", "max_turns", cfg.maxTurns, 1, 50);
    integer("phrase_s", "phrase_s", cfg.maxPhraseSec, 3, 30);
    if (server.hasArg("temperature")) {
        cfg.temperature = constrain(server.arg("temperature").toFloat(), 0.0f, 2.0f);
        p.putFloat("temp", cfg.temperature);
    }
    if (server.hasArg("radar")) {
        cfg.radar = server.arg("radar") != "0";
        p.putBool("radar", cfg.radar);
    }
    unlock();
    p.end();
    server.send(200, "application/json", configJson());
}

void DoorDialog::handleStart(WebServer& server) {
    server.sendHeader("Access-Control-Allow-Origin", "*");
    lock();
    bool hasServer = cfg.server.length() > 0;
    unlock();
    if (!hasServer) {
        server.send(400, "application/json", "{\"error\":\"Адрес сервера диалога не задан\"}");
        return;
    }
    if (state != ST_IDLE && state != ST_SLEEPING) {
        server.send(409, "application/json", "{\"error\":\"Разговор уже идет\"}");
        return;
    }
    lock(); source = "панель"; unlock();
    startReq = true;
    if (task) xTaskNotifyGive(task);
    server.send(202, "application/json", "{\"started\":true}");
}

void DoorDialog::handleStop(WebServer& server) {
    server.sendHeader("Access-Control-Allow-Origin", "*");
    startReq = false;
    stopReq = true;
    DoorAudio::spkStop();
    if (task) xTaskNotifyGive(task);
    server.send(200, "application/json", "{\"stopping\":true}");
}

static uint32_t sleepLeft() {
    if (state != ST_SLEEPING) return 0;
    int32_t left = (int32_t)(sleepUntil - millis());
    return left > 0 ? (left + 999) / 1000 : 0;
}

void DoorDialog::handleStatus(WebServer& server) {
    String j;
    j.reserve(4096);
    DialogState s = state;
    j = "{\"state\":\"" + String(STATE_NAMES[s]) + "\",\"running\":" + (s != ST_IDLE && s != ST_SLEEPING ? "true" : "false") +
        ",\"session\":" + session + ",\"turn\":" + turn + ",\"sleep_left_s\":" + sleepLeft() +
        ",\"history\":" + historyCount + ",\"uptime_ms\":" + millis();
    lock();
    j += ",\"source\":\"" + jsonEscape(source) + "\",\"last_error\":\"" + jsonEscape(lastError) +
         "\",\"ended_reason\":\"" + jsonEscape(endReason) + "\",\"log\":[";
    bool first = true;
    for (const LogItem &it : logq) {
        if (!first) j += ",";
        first = false;
        j += "{\"ms\":" + String(it.ms) + ",\"kind\":\"" + it.kind + "\",\"text\":\"" + jsonEscape(it.text) + "\"";
        if (it.meta.length()) j += "," + it.meta;
        j += "}";
    }
    unlock();
    j += "]}";
    server.sendHeader("Access-Control-Allow-Origin", "*");
    server.sendHeader("Cache-Control", "no-store");
    server.send(200, "application/json", j);
}

String DoorDialog::statusJson() {
    lock();
    String j = "{\"server\":\"" + jsonEscape(cfg.server) + "\",\"radar\":" + (cfg.radar ? "true" : "false");
    unlock();
    j += ",\"state\":\"" + String(STATE_NAMES[state]) + "\",\"sleep_left_s\":" + sleepLeft() + "}";
    return j;
}
