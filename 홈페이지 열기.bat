@echo off
rem 블로그 작업 홈페이지를 켜고 브라우저로 연다. 창을 닫으면 홈페이지도 꺼진다.
chcp 65001 >nul
cd /d "%~dp0"
start "blog-homepage" python -m app.server
timeout /t 4 /nobreak >nul
start "" http://127.0.0.1:8000
