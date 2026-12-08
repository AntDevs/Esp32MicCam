#ifndef DOOR_DIALOG_H
#define DOOR_DIALOG_H

#include <Arduino.h>
#include <WebServer.h>

// Голосовой диалог у двери. ESP32 - центр разговора, серверы - сервисы:
//   1. Радар видит человека -> ESP32 просит TTS озвучить приветствие и играет его.
//   2. Микрофон -> поток на STT сервер (POST {server}/device/stt). Сервер сам находит конец фразы
//      и возвращает текст; если гость молчит no_speech_sec, диалог засыпает на sleep_sec.
//   3. ESP32 собирает запрос к LLM (промпт, история за history_min минут, лимит токенов)
//      и отправляет его в Ollama /api/chat (по умолчанию через прокси {server}/device/llm).
//   4-7. Ответ LLM -> TTS ({server}/device/tts, сервер чистит текст) -> WAV -> динамик.
//
// HTTP API (панель работает только с ESP32):
//   GET  /dialog/start   - начать разговор (в том числе во время сна)
//   GET  /dialog/stop    - закончить разговор / прервать сон
//   GET  /dialog/status  - состояние и журнал разговора
//   GET  /dialog/config  - настройки; GET или POST с полями - изменить (хранятся в NVS "dialog")
class DoorDialog {
public:
    void begin();
    // Вызывать при смене состояния радара: разговор начинается при появлении человека
    void onPresence(bool present);
    static void handleConfig(WebServer& server);
    static void handleStart(WebServer& server);
    static void handleStop(WebServer& server);
    static void handleStatus(WebServer& server);
    // Фрагмент для /api/status: {"server":"...","radar":true,"state":"idle","sleep_left_s":0}
    static String statusJson();
};

extern DoorDialog doorDialog;
#endif
