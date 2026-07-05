@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo   품목 현지가격 탐색 - 5 에이전트 하네스
echo   브라우저가 자동으로 열립니다. 이 창은 닫지 마세요.
echo   종료하려면 이 창에서 Ctrl + C 를 누르세요.
echo ============================================================
python server.py
if errorlevel 1 (
  echo.
  echo [오류] python 실행에 실패했습니다. Python 3 이 설치되어 있는지 확인하세요.
  echo        https://www.python.org/downloads/  에서 설치 가능합니다.
  pause
)
