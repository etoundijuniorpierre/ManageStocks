@echo off
rem Compile le noyau natif avec g++ (MinGW-w64). Resultat : trieur\calcul.dll
cd /d "%~dp0"
g++ -std=c++20 -O3 -ffast-math -static -shared -s -Wall -Wextra -o ..\trieur\calcul.dll noyau.cpp
if errorlevel 1 (echo Echec de la compilation. & exit /b 1)
echo calcul.dll est pret.
