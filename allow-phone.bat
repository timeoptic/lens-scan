@echo off
chcp 65001 >nul
rem เปิดพอร์ต 8095 ให้เฉพาะเครื่องในวง Wi-Fi เดียวกัน (ทำครั้งเดียว)
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath '%~f0'" & exit /b)
netsh advfirewall firewall delete rule name="Lens Scan 8095" >nul
netsh advfirewall firewall add rule name="Lens Scan 8095" dir=in action=allow protocol=TCP localport=8095 remoteip=localsubnet profile=any
pause
