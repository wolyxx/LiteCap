# assets

Статичные файлы программы.

`icon.ico` — значок окна и exe: `LiteCap.spec` берёт его из `icon=` и кладёт в `datas`,
поэтому в сборке он лежит в `_internal\assets`. Ищет его `asset_path()` в `app/main.py`:
сначала `sys._MEIPASS/assets`, потом `assets/` рядом с пакетом. Записи в файле — PNG, их
разбирает `app/ico.py`, если плагина `qico` нет.
