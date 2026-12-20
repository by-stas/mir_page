## Проверка программ в версии 7

После установки сайта подключите отдельную машину по ISOLATION_RU.md. Пока она не подключена, запуск Python и C++ отключён. Не ставьте judge/setup-vm.sh на сервер сайта. Если обновляете версию 6, закройте старые вкладки и откройте сайт заново. FastAPI больше не раздаёт прежние браузерные компиляторы. Если Nginx раздавал их напрямую, удалите такие правила и перенесите запреты из deploy/nginx.conf в блок HTTPS, затем проверьте nginx -t и перезагрузите Nginx. Не публикуйте каталог проекта как статический сайт. Не меняйте действующие пути к сертификатам.

Инструкция по обновлению, навигации и восстановлению пароля — UPDATE_RU.md.

# SkillHub 7 на Ubuntu Server 24.04 LTS

Сайт работает в корне отдельного домена, например https://school.example.org/. Замените school.example.org, admin@example.org и USER@SERVER своими значениями. Нужны права sudo, интернет, свободный локальный порт 8000 и прямой доступ к Nginx снаружи по TCP 80 и 443. Для схемы с уже существующим прокси или балансировщиком используйте конфигурацию вручную. На действующей установке смотрите раздел 5.

## 1. Домен и архив

В DNS создайте запись A для домена сайта с публичным IPv4 сервера. Добавляйте AAAA только при рабочем IPv6. Проверьте правила сети, облачного firewall и NAT. Оставьте доступ к SSH. Порт 8000 не открывайте наружу. Не создавайте второй виртуальный хост с тем же доменом. Установщик использует стандартный Nginx Ubuntu с IPv6 и Certbot из apt.

На своём компьютере из папки с архивом выполните

```bash
scp SkillHub_7.zip USER@SERVER:~/
ssh USER@SERVER
```

На сервере для новой установки

```bash
sudo apt update
sudo apt install -y unzip
getent ahosts school.example.org
sudo mkdir -p /opt/brmiroslav
sudo unzip ~/SkillHub_7.zip -d /opt/brmiroslav
cd /opt/brmiroslav
sha256sum -c SHA256SUMS
```

Убедитесь, что адрес правильный и проверки прошли. Для нового сайта переходите к разделу 3.

## 2. Если нужно перенести существующие учётные записи и занятия

Остановите старое приложение и сделайте резервную копию всей папки данных. По умолчанию это local_fastapi/data, при заданном KLASS_DATA_DIR используйте его значение. Перенесите каталог целиком, включая файлы SQLite, files и backups. Пример для PowerShell из корня старого проекта

```powershell
scp -r .\local_fastapi\data USER@SERVER:~/skillhub-import
```

На новом сервере выполните команды только для пустого каталога назначения

```bash
test -f ~/skillhub-import/klass.sqlite3
sudo install -d -m 700 /var/lib/brmiroslav
sudo cp -a ~/skillhub-import/. /var/lib/brmiroslav/
sudo ls -l /var/lib/brmiroslav/klass.sqlite3
```

Если база не найдена, остановитесь и проверьте путь. Скрипт назначит владельца данных и применит миграции. Старый администратор сохраняет свой пароль. Удалите временную копию из домашнего каталога после проверки переноса, сохранив отдельную защищённую резервную копию.

## 3. Установка и HTTPS

```bash
cd /opt/brmiroslav
sudo bash deploy/install.sh school.example.org admin@example.org
```

Скрипт устанавливает зависимости, создаёт служебного пользователя, окружение Python и службу systemd. На новой базе введите ФИО администратора и дважды пароль от 12 до 128 символов. При вводе пароль не отображается. Если перенесённая база пустая и в ней нет администратора, после сообщения установщика выполните команду ниже и повторите install.sh

```bash
sudo -u brmiroslav env KLASS_DATA_DIR=/var/lib/brmiroslav /opt/brmiroslav/.venv/bin/python /opt/brmiroslav/deploy/create_admin.py
```

Во время выпуска сертификата прочитайте условия Let's Encrypt и ответьте на запрос Certbot. Если проверка домена не прошла, исправьте DNS и доступ к порту 80, затем повторите только этап HTTPS

```bash
cd /opt/brmiroslav
sudo bash deploy/https.sh school.example.org admin@example.org
```

Nginx перенаправляет HTTP на HTTPS, сохраняет имя сайта и передаёт протокол приложению. Uvicorn слушает 127.0.0.1:8000 в одном процессе. Параметры находятся в /etc/brmiroslav.env. Вход на сервере требует HTTPS. Сайт открывает самостоятельную регистрацию учеников. Служебные данные лежат вне каталога кода. Для проверки Python и C++ подключите вторую ВМ по ISOLATION_RU.md.

## 4. Проверка

```bash
sudo systemctl status brmiroslav nginx --no-pager
sudo nginx -t
curl -fsS http://127.0.0.1:8000/healthz
curl -fsS https://school.example.org/healthz
sudo systemctl status certbot.timer --no-pager
sudo certbot renew --dry-run
```

Оба адреса healthz должны вернуть {"ok":true}. Откройте https://school.example.org/login, войдите как администратор. Создайте занятие и проверьте журнал из второго браузера под тестовой учётной записью ученика. При ошибке 502 проверьте службу и локальный healthz. При ошибке 403 проверьте KLASS_DOMAIN, исходный адрес сайта и X-Forwarded-Proto. Журнал службы доступен командой

```bash
sudo journalctl -u brmiroslav -n 100 --no-pager
```

## 5. Обновление версий 5 и 6

Для уже настроенного HTTPS и стандартных каталогов ниже оставьте существующий Nginx и окружение. Загрузите архив в домашний каталог, как в разделе 1. Проверьте KLASS_DATA_DIR и при необходимости замените путь к данным в командах. Выполняйте по очереди, при ошибке остановитесь.

```bash
sudo systemctl stop brmiroslav
backup=/var/backups/skillhub-$(date +%Y%m%d-%H%M%S)
sudo install -d -m 700 "$backup"
sudo cp -a /opt/brmiroslav "$backup/app"
sudo cp -a /var/lib/brmiroslav "$backup/data"
echo "$backup"
sudo unzip -o ~/SkillHub_7.zip -d /opt/brmiroslav
cd /opt/brmiroslav
sha256sum -c SHA256SUMS
sudo .venv/bin/python -m pip install -r requirements.txt
sudo systemctl start brmiroslav
curl --retry 10 --retry-connrefused --retry-delay 1 -fsS http://127.0.0.1:8000/healthz
```

Проверьте сайт по разделу 4. При откате остановите службу, сохраните текущие каталоги под новыми именами и верните вместе app и data из одной резервной копии с сохранением владельцев, затем запустите службу. Храните резервные копии отдельно от общедоступного каталога.

## Справка

- [Uvicorn, параметры прокси](https://uvicorn.dev/settings/)
- [Certbot, выпуск и продление](https://eff-certbot.readthedocs.io/en/stable/using.html)
- [Nginx, проксирование](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)
