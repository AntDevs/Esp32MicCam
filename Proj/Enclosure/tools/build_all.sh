#!/bin/sh
# Полная пересборка: модель (FCStd/STL/STEP) -> 2D виды -> чертеж -> превью с размерами.
# Запуск из любой папки: sh tools/build_all.sh
set -e
cd "$(dirname "$0")/.."
FC="flatpak run --command=freecadcmd org.freecad.FreeCAD"
$FC DoorCamEnclosure.FCMacro
$FC tools/export_views.py
python3 tools/drawing.py
python3 tools/previews.py
rm -rf tools/__pycache__ ./*.FCBak   # _build/ оставляем (в .gitignore): для быстрой перерисовки чертежа
