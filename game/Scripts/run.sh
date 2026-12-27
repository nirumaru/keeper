#!/bin/sh
# Runs build steps in Unreal without opening its window: sh run.sh textures,meshes
export KEEPER_STEPS="$1"
cd "$(dirname "$0")/.." || exit 1
"/c/Program Files/Epic Games/UE_5.8/Engine/Binaries/Win64/UnrealEditor-Cmd.exe" "$(pwd -W)/Keeper.uproject" -ExecutePythonScript="$(pwd -W)/Scripts/build.py" -unattended -nosplash -nopause -RenderOffscreen -stdout -FullStdOutLogOutput 2>&1 |
	grep -E "KEEPER|LogPython: Error|Error:|Fatal|Assertion" | grep -v "^$" | cut -c1-420
