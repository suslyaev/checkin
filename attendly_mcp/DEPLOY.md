# Удалённый MCP для Studio

Для сотрудников точка входа находится в **Studio → Меню → Ключи и подключения MCP** (`/studio/mcp/`). Страница показывает адрес и инструкции с учётом настроенного домена.

- **ChatGPT**. В [ChatGPT Plugins](https://chatgpt.com/plugins) выберите «+» → Add custom MCP server, введите адрес с путём `/mcp`, выберите OAuth с динамической регистрацией клиента (DCR), подтвердите создание и войдите в Studio. Согласие по умолчанию разрешает только чтение. Доступность зависит от настроек аккаунта и рабочего пространства. См. [инструкцию OpenAI](https://developers.openai.com/plugins/deploy/connect-chatgpt) и [требования OAuth](https://developers.openai.com/plugins/build/auth).
- **Другой клиент**. Создайте ключ для него в Studio, выберите Streamable HTTP и задайте заголовок `Authorization: Bearer <ключ>`. Секрет виден только при создании и перевыпуске. Перевыпуск аннулирует прежний ключ. Удаление подключения ChatGPT требует повторной авторизации для возобновления доступа.

Срок обоих видов доступа 30 дней, без автоматического продления. Хранятся хеши ключей. Смена пароля аннулирует их. Передача персональных данных внешнему сервису должна быть разрешена организацией. Проверьте роль сотрудника, особенно глобальные права на контакты и сотрудников. Для теста начните с чтения.

## Настройка администратором

1. Настройте один публичный домен с HTTPS. Веб-процесс Django и отдельный процесс MCP должны читать одинаковые настройки БД, SECRET_KEY и следующие значения из окружения. Замените пример своим доменом, добавьте его в HOST и HTTPS-адрес в CSRF_TRUSTED_ORIGINS. Прокси должен перезаписывать X-Forwarded-Proto, а прямой доступ к внутренним портам должен быть закрыт.

```dotenv
STUDIO_ENABLED=True
DEBUG=False
MCP_PUBLIC_ORIGIN=https://events.example.org
SESSION_COOKIE_SECURE=True
CSRF_COOKIE_SECURE=True
```

2. В штатном окружении Django выполните `python manage.py migrate` для создания таблицы доступа и перезапустите веб-приложение. Для процесса MCP из корня проекта выполните следующие команды. Запускайте последнюю команду как отдельную службу от непривилегированного пользователя с рабочим каталогом проекта.

```bash
python3.12 -m venv attendly_mcp/venv
attendly_mcp/venv/bin/python -m pip install -r attendly_mcp/requirements.txt
attendly_mcp/venv/bin/python -m uvicorn attendly_mcp.http:app --host 127.0.0.1 --port 8765 --lifespan on
```

3. В HTTPS-блок Nginx добавьте точный маршрут. Остальные пути, включая `/studio/`, `/mcp-oauth/`, `/.well-known/oauth-authorization-server` и `/.well-known/oauth-protected-resource` с суффиксом `/mcp` и без него, должны попадать в Django. Проверьте правила блокировки скрытых каталогов. Не кешируйте ответы и не журналируйте заголовки авторизации, тела запросов или параметры OAuth. Ограничьте частоту запросов к публичным точкам входа на прокси.

```nginx
location = /mcp {
    client_max_body_size 1m;
    proxy_pass http://127.0.0.1:8765;
    proxy_http_version 1.1;
    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-Proto https;
    proxy_set_header Authorization $http_authorization;
    proxy_buffering off;
    proxy_cache off;
}
```

4. Проверьте конфигурацию Nginx перед перезагрузкой. Запрос без ключа должен вернуть 401 и WWW-Authenticate с адресом метаданных. Оба документа обнаружения должны вернуть JSON с правильным доменом.

```bash
curl -i https://events.example.org/mcp
curl -i https://events.example.org/.well-known/oauth-protected-resource/mcp
curl -i https://events.example.org/.well-known/oauth-authorization-server
```

5. Подключите тестовую учётную запись через ChatGPT. Проверьте список мероприятий и отзыв доступа в Studio. Сервер поддерживает публичный клиент ChatGPT с PKCE S256 и точными путями возврата на chatgpt.com. Для других клиентов предусмотрены личные ключи.

При смене домена перевыпустите личные ключи и заново подключите ChatGPT. Чтобы отключить внешние вызовы, остановите процесс MCP и уберите маршрут прокси. Пустой MCP_PUBLIC_ORIGIN отключает обнаружение OAuth и запуск HTTP-сервера.

## Тесты без рабочей БД

```bash
USE_POSTGRES=False STUDIO_ENABLED=True DEBUG=False MCP_PUBLIC_ORIGIN=https://testserver attendly_mcp/venv/bin/python manage.py test attendly_mcp.remote_checks attendly_mcp.checks studio
```
