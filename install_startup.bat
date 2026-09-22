@echo off
rem Creates a Startup shortcut so PhD Tracker launches (and pops its reminder) at login.
rem Run this once on EACH PC, from the folder containing phd_tracker.py.
rem Re-run it after moving the folder: it replaces the shortcut.
set STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup
set SCRIPT=%~dp0phd_tracker.py
rem Remove the shortcut left by the old "Focus Tracker" version, if any.
del "%STARTUP%\FocusTracker.lnk" 2>nul && echo Removed old Focus Tracker startup shortcut.
powershell -NoProfile -Command ^
 "$w=New-Object -ComObject WScript.Shell;" ^
 "$s=$w.CreateShortcut($env:APPDATA+'\Microsoft\Windows\Start Menu\Programs\Startup\PhDTracker.lnk');" ^
 "$s.TargetPath=(Get-Command pythonw.exe).Source;" ^
 "$s.Arguments='\"%SCRIPT%\"';" ^
 "$s.WorkingDirectory='%~dp0';" ^
 "$s.Save()"
echo Done. PhD Tracker will start automatically at login.
pause
