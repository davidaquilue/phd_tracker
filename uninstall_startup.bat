@echo off
rem Removes the Startup shortcut, so PhD Tracker no longer launches at login.
rem Your logs, goals and config.json are not touched.
set STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup
set FOUND=
if exist "%STARTUP%\PhDTracker.lnk"   del "%STARTUP%\PhDTracker.lnk"   & set FOUND=1
if exist "%STARTUP%\FocusTracker.lnk" del "%STARTUP%\FocusTracker.lnk" & set FOUND=1
if defined FOUND (echo Removed. PhD Tracker will no longer start at login.) else (echo No startup shortcut found.)
pause
