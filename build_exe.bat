@echo off
REM ==== Construye roller_boulder.exe ====
REM Pon este archivo en la misma carpeta que roller_boulder.py (y tu icono .ico)
cd /d "%~dp0"

echo [1/3] Instalando pygame y pyinstaller en el MISMO Python...
py -m pip install --upgrade pygame pyinstaller || python -m pip install --upgrade pygame pyinstaller

echo [2/3] Comprobando que pygame se importa...
py -c "import pygame; print('pygame', pygame.version.ver)" || python -c "import pygame; print('pygame', pygame.version.ver)"

echo [3/3] Construyendo el ejecutable...
set ICON=
for %%f in (*.ico) do set ICON=--icon "%%f"
py -m PyInstaller --noconfirm --clean --onefile --windowed --name RollerBoulder %ICON% --collect-all pygame roller_boulder.py || python -m PyInstaller --noconfirm --clean --onefile --windowed --name RollerBoulder %ICON% --collect-all pygame roller_boulder.py

echo.
echo Listo: el juego esta en la carpeta dist\RollerBoulder.exe
pause
