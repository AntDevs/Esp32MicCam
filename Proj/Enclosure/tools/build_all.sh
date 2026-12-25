#!/bin/sh
# Полная пересборка: модель (FCStd, STEP, STL), чертеж и превью. Запуск: sh tools/build_all.sh
# Модель и выгрузка видов независимы друг от друга, чертеж и превью - тоже: идут параллельно.
cd "$(dirname "$0")/.." || exit 1
FC="flatpak run --command=freecadcmd org.freecad.FreeCAD"
$FC DoorCamEnclosure.FCMacro & model=$!
$FC tools/export_views.py & views=$!
wait $views || exit 1
python3 tools/drawing.py & drawing=$!
python3 tools/previews.py & previews=$!
rc=0
for p in $model $drawing $previews; do wait "$p" || rc=1; done
rm -rf tools/__pycache__ ./*.FCBak
exit $rc
