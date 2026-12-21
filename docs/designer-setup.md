# Подключение дизайнера (Windows) — один раз, ~15 минут

Нужно: Windows 10/11, учётная запись GitHub, приглашение в репозиторий `ufaclc-a11y/clc-ufa` с правом Write (его отправляет владелец, принять письмо на почте).

## 1. Установить программы
Откройте PowerShell и выполните по очереди (или установите вручную с сайтов):
```powershell
winget install -e --id Python.Python.3.12
winget install -e --id Git.Git
winget install -e --id OpenJS.NodeJS.LTS
```
Закройте и снова откройте PowerShell, затем:
```powershell
python -m pip install Pillow
```
Проверка: `python -c "import tkinter; from PIL import Image, ImageTk; print('OK')"`, `git --version`, `node --version` (нужен Node 22 — при необходимости `winget install OpenJS.NodeJS --version 22...` или с nodejs.org).

## 2. Настроить Git (своё имя и почту)
```powershell
git config --global user.name "Имя Фамилия"
git config --global user.email "почта@example.com"
```

## 3. Скачать программу
```powershell
cd D:\
git clone https://github.com/ufaclc-a11y/clc-ufa.git CLC-photo
```
При первом обращении откроется окно входа в GitHub — войдите своей учётной записью (токены в файлы не записывать).

## 4. Каждый день
1. Положите новые фото в папку `D:\CLC-photo\NewPhoto`.
2. Запустите `D:\CLC-photo\publish_photos.cmd`.
3. Отметьте категории у каждого фото, нажмите «🚀 Опубликовать на сайт».
4. Дождитесь сообщения об успехе. Если ошибка — не удаляйте `NewPhoto\.publisher`, повторите кнопку.

## Обновление программы
Не делайте `git pull` в папке с невыложенными фото. Сначала опубликуйте всё, потом
`git pull` в `D:\CLC-photo` (или скачайте свежие файлы программы).

Подробности: `docs/photo-publisher.md`.
