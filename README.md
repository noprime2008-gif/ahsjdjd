# SIF4T × DIABLO — Python Edition

Flask + SQLite + python-telegram-bot. The admin panel is HTML/CSS; bot, API and database logic are Python.

## Run locally
1. Install Python 3.10+.
2. Copy `.env.example` to `.env` and set `BOT_TOKEN`, `ADMIN_PASSWORD`, `SECRET_KEY`, and public `APP_URL`.
3. Install dependencies: `pip install -r requirements.txt`
4. Start: `python app.py`
5. Admin: `http://127.0.0.1:5000/login`

## Configure Telegram
- Add the bot as administrator to each force-join channel so `get_chat_member` can check membership.
- In Admin, add each channel's chat ID (`@publicchannel` or numeric `-100...`) and invite URL.
- Configure tasks, coupon codes and VPLink settings in Admin.
- Use one running web instance only: Telegram polling and SQLite are designed for a single process. The supplied Procfile uses one Gunicorn worker for that reason.

## Important
- Use HTTPS in production and set a strong random `SECRET_KEY` and `ADMIN_PASSWORD`.
- Back up `data.sqlite3` regularly.
- VPLink verification depends on the external VPLink redirect/ad completing and returning to `/verify.html`; external provider/API behavior cannot be guaranteed by this project.
- Admin is password protected. Change the default password before deployment.
- Test channel membership, referral, task claims, coupon stock and cooldowns with a test bot before going live.
