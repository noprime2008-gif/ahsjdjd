import os, time, secrets, threading, sqlite3, json, asyncio, urllib.parse, urllib.request
from functools import wraps
from flask import Flask, request, jsonify, render_template, redirect, url_for, session, flash
from dotenv import load_dotenv
load_dotenv()
BASE=os.path.dirname(os.path.abspath(__file__)); DB=os.getenv('DATABASE_PATH',os.path.join(BASE,'data.sqlite3'))
app=Flask(__name__); app.secret_key=os.getenv('SECRET_KEY','CHANGE-ME-'+secrets.token_hex(16))
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax')

def conn():
 c=sqlite3.connect(DB, timeout=20); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); c.execute('PRAGMA journal_mode=WAL'); return c

def init_db():
 with conn() as c:
  c.executescript('''CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, username TEXT DEFAULT '', points INTEGER DEFAULT 0, referrals INTEGER DEFAULT 0, referred_by TEXT, verified INTEGER DEFAULT 0, tasks TEXT DEFAULT '[]', last_redeem INTEGER DEFAULT 0, last_vplink INTEGER DEFAULT 0, banned INTEGER DEFAULT 0, joined INTEGER);
  CREATE TABLE IF NOT EXISTS channels(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, chat_id TEXT, invite_link TEXT);
  CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,title TEXT,link TEXT,button_text TEXT,points INTEGER,active INTEGER DEFAULT 1,created INTEGER);
  CREATE TABLE IF NOT EXISTS codes(id INTEGER PRIMARY KEY AUTOINCREMENT,code TEXT UNIQUE,status TEXT DEFAULT 'unused',used_by TEXT,used_at INTEGER,created INTEGER);
  CREATE TABLE IF NOT EXISTS tokens(token TEXT PRIMARY KEY,user_id TEXT,created INTEGER,completed INTEGER,status TEXT DEFAULT 'pending',ip TEXT);
  CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
  CREATE TABLE IF NOT EXISTS ip_limits(ip TEXT,day TEXT,count INTEGER,PRIMARY KEY(ip,day));''')
  defaults={'redeem_cost':'4','redeem_cooldown_seconds':'3600','welcome_message':'Welcome! Complete tasks, invite friends, and redeem reward codes.','website_link':'','vplink_api_key':os.getenv('VPLINK_API_KEY',''),'vplink_base_url':'https://vplink.in/api','vplink_points':'4','vplink_cooldown_seconds':'86400'}
  for k,v in defaults.items(): c.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',(k,v))

def setting(k, default=''):
 with conn() as c:
  r=c.execute('SELECT value FROM settings WHERE key=?',(k,)).fetchone(); return r['value'] if r else default

def set_setting(k,v):
 with conn() as c:c.execute('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(k,str(v)))
def get_user(uid):
 with conn() as c:
  r=c.execute('SELECT * FROM users WHERE id=?',(str(uid),)).fetchone(); return dict(r) if r else None
def upsert_user(uid,username='',ref=None):
 with conn() as c:
  row=c.execute('SELECT * FROM users WHERE id=?',(str(uid),)).fetchone()
  if row: c.execute('UPDATE users SET username=? WHERE id=?',(username,str(uid)))
  else:
   valid=ref if ref and str(ref).isdigit() and str(ref)!=str(uid) and c.execute('SELECT 1 FROM users WHERE id=?',(str(ref),)).fetchone() else None
   c.execute('INSERT INTO users(id,username,referred_by,joined) VALUES(?,?,?,?)',(str(uid),username,valid,int(time.time()*1000)))
  return dict(c.execute('SELECT * FROM users WHERE id=?',(str(uid),)).fetchone())
def channels():
 with conn() as c:return [dict(x) for x in c.execute('SELECT * FROM channels ORDER BY id')]
def admin_required(f):
 @wraps(f)
 def w(*a,**kw):
  if not session.get('admin'): return redirect(url_for('login'))
  return f(*a,**kw)
 return w
@app.get('/')
def home(): return redirect('/admin')
@app.get('/admin')
@admin_required
def admin():
 with conn() as c:
  stats={'users':c.execute('SELECT COUNT(*) n FROM users').fetchone()['n'],'codes':c.execute("SELECT COUNT(*) n FROM codes WHERE status='unused'").fetchone()['n'],'used':c.execute("SELECT COUNT(*) n FROM codes WHERE status='used'").fetchone()['n'],'tasks':c.execute('SELECT COUNT(*) n FROM tasks').fetchone()['n']}
  users=[dict(x) for x in c.execute('SELECT * FROM users ORDER BY joined DESC LIMIT 100')]
  codes=[dict(x) for x in c.execute('SELECT * FROM codes ORDER BY created DESC LIMIT 100')]
  tasks=[dict(x) for x in c.execute('SELECT * FROM tasks ORDER BY created DESC')]
 return render_template('admin.html',stats=stats,users=users,codes=codes,tasks=tasks,channels=channels(),s={k:setting(k) for k in ['redeem_cost','redeem_cooldown_seconds','welcome_message','website_link','vplink_api_key','vplink_base_url','vplink_points','vplink_cooldown_seconds']})
@app.route('/login',methods=['GET','POST'])
def login():
 if request.method=='POST':
  if secrets.compare_digest(request.form.get('password',''),os.getenv('ADMIN_PASSWORD','change-this-password')): session['admin']=True; return redirect('/admin')
  flash('Invalid password')
 return render_template('login.html')
@app.get('/logout')
def logout(): session.clear(); return redirect('/login')
@app.post('/admin/code')
@admin_required
def add_code():
 raw=request.form.get('codes',''); items=[x.strip() for x in raw.replace(',','\n').splitlines() if x.strip()]
 with conn() as c:
  for code in items: c.execute('INSERT OR IGNORE INTO codes(code,created) VALUES(?,?)',(code,int(time.time()*1000)))
 flash(f'{len(items)} code(s) processed'); return redirect('/admin')
@app.post('/admin/task')
@admin_required
def add_task():
 import uuid
 with conn() as c:c.execute('INSERT INTO tasks VALUES(?,?,?,?,?,?,?)',(uuid.uuid4().hex[:12],request.form['title'],request.form['link'],request.form.get('button_text','Open Task'),max(0,int(request.form.get('points',1))),1,int(time.time()*1000)))
 return redirect('/admin')
@app.post('/admin/task/delete/<tid>')
@admin_required
def delete_task(tid):
 with conn() as c:c.execute('DELETE FROM tasks WHERE id=?',(tid,))
 return redirect('/admin')
@app.post('/admin/channel')
@admin_required
def add_channel():
 with conn() as c:c.execute('INSERT INTO channels(title,chat_id,invite_link) VALUES(?,?,?)',(request.form['title'],request.form['chat_id'],request.form['invite_link']))
 return redirect('/admin')
@app.post('/admin/channel/delete/<int:cid>')
@admin_required
def del_channel(cid):
 with conn() as c:c.execute('DELETE FROM channels WHERE id=?',(cid,))
 return redirect('/admin')
@app.post('/admin/settings')
@admin_required
def save_settings():
 keys=['redeem_cost','redeem_cooldown_seconds','welcome_message','website_link','vplink_api_key','vplink_base_url','vplink_points','vplink_cooldown_seconds']
 for k in keys:set_setting(k,request.form.get(k,''))
 flash('Settings saved'); return redirect('/admin')
@app.post('/admin/user/<uid>')
@admin_required
def user_action(uid):
 action=request.form.get('action')
 with conn() as c:
  if action=='ban':c.execute('UPDATE users SET banned=1 WHERE id=?',(uid,))
  elif action=='unban':c.execute('UPDATE users SET banned=0 WHERE id=?',(uid,))
  elif action=='add':c.execute('UPDATE users SET points=points+? WHERE id=?',(int(request.form.get('points',0)),uid))
 return redirect('/admin')
@app.get('/verify.html')
def verify_page():return render_template('verify.html')
@app.post('/api/verify-token')
def verify_token():
 token=str(request.json.get('token','') if request.is_json else request.form.get('token','')).strip(); ip=request.headers.get('X-Forwarded-For',request.remote_addr or 'unknown').split(',')[0][:64]
 if not token or len(token)>128:return jsonify(ok=False,error='Invalid token'),400
 now=int(time.time()*1000); day=time.strftime('%Y-%m-%d',time.gmtime())
 with conn() as c:
  row=c.execute('SELECT * FROM tokens WHERE token=?',(token,)).fetchone()
  if not row or row['status']!='pending':return jsonify(ok=False,error='Token invalid or already used'),400
  user=c.execute('SELECT * FROM users WHERE id=?',(row['user_id'],)).fetchone()
  if not user or user['banned']:return jsonify(ok=False,error='Account banned'),403
  lim=c.execute('SELECT count FROM ip_limits WHERE ip=? AND day=?',(ip,day)).fetchone(); count=lim['count'] if lim else 0
  if count>=3:
   c.execute('UPDATE users SET banned=1 WHERE id=?',(row['user_id'],)); c.execute("UPDATE tokens SET status='used',ip=? WHERE token=?",(ip,token)); return jsonify(ok=False,error='Daily IP limit exceeded'),403
  c.execute('INSERT INTO ip_limits VALUES(?,?,1) ON CONFLICT(ip,day) DO UPDATE SET count=count+1',(ip,day)); c.execute("UPDATE tokens SET status='completed',completed=?,ip=? WHERE token=?",(now,ip,token))
 return jsonify(ok=True,message='Success! Return to Telegram and verify.')
@app.get('/api/health')
def health():return jsonify(ok=True,bot_configured=bool(os.getenv('BOT_TOKEN')),database='sqlite')

# Telegram bot runs in a background thread; webhook-free polling is suitable for one instance.
def run_bot():
 # Telegram polling runs in a background thread, so install a dedicated asyncio loop.
 asyncio.set_event_loop(asyncio.new_event_loop())
 token=os.getenv('BOT_TOKEN','').strip()
 if not token or token=='MY_BOT_TOKEN': print('Bot disabled: set BOT_TOKEN'); return
 try:
  from telegram import Update,InlineKeyboardButton,InlineKeyboardMarkup
  from telegram.ext import Application,CommandHandler,CallbackQueryHandler,ContextTypes
  async def start(update:Update,ctx:ContextTypes.DEFAULT_TYPE):
   uid=str(update.effective_user.id); ref=ctx.args[0] if ctx.args else None; u=upsert_user(uid,update.effective_user.username or update.effective_user.full_name,ref)
   ch=channels()
   if ch and not u['verified']:
    kb=[[InlineKeyboardButton('📢 '+x['title'],url=x['invite_link'])] for x in ch]+[[InlineKeyboardButton('✅ Verify',callback_data='verify')]]
    await update.message.reply_text('Please join all channels, then tap Verify.',reply_markup=InlineKeyboardMarkup(kb));return
   await menu(update.message.reply_text,uid)
  async def menu(send,uid):
   u=get_user(uid); text=f"{setting('welcome_message')}\n\n💰 Balance: {u['points']} points"
   kb=[[InlineKeyboardButton('💰 Points',callback_data='points'),InlineKeyboardButton('📋 Tasks',callback_data='tasks')],[InlineKeyboardButton('🎁 Redeem',callback_data='redeem'),InlineKeyboardButton('🔗 VPLink',callback_data='vp')],[InlineKeyboardButton('👥 Refer',callback_data='refer')]]
   await send(text,reply_markup=InlineKeyboardMarkup(kb))
  async def active(update):
   uid=str(update.effective_user.id);u=upsert_user(uid,update.effective_user.username or '')
   if u['banned']: await update.effective_message.reply_text('Your account is banned.');return None
   if channels() and not u['verified']:await update.effective_message.reply_text('Join channels first using /start.');return None
   return u
  async def points(update,ctx):
   u=active_user(update)
   if u: await update.message.reply_text(f"Balance: {u['points']} points\nReferrals: {u['referrals']}")
  def active_user(update):
   return get_user(update.effective_user.id)
  async def tasks_cmd(update,ctx):
   u=await active(update)
   if not u:return
   with conn() as c:ts=[dict(x) for x in c.execute('SELECT * FROM tasks WHERE active=1')]
   kb=[]; lines=['Available tasks:']
   for t in ts:
    done=t['id'] in json.loads(u['tasks']);lines.append(f"{'✅' if done else '🎯'} {t['title']} (+{t['points']})")
    if not done:kb.append([InlineKeyboardButton(t['button_text'],url=t['link']),InlineKeyboardButton('Claim',callback_data='task:'+t['id'])])
   await update.message.reply_text('\n'.join(lines),reply_markup=InlineKeyboardMarkup(kb) if kb else None)
  async def refer(update,ctx):
   u=await active(update)
   if u:await update.message.reply_text(f"Your referral link:\nhttps://t.me/{ctx.bot.username}?start={u['id']}\nEarn 1 point when your friend verifies.")
  async def redeem(update,ctx):
   u=await active(update)
   if not u:return
   now=int(time.time()*1000);cost=int(setting('redeem_cost','4'));cool=int(setting('redeem_cooldown_seconds','3600'))*1000
   if u['points']<cost:await update.effective_message.reply_text(f'Need {cost} points.');return
   if u['last_redeem'] and now-u['last_redeem']<cool:await update.effective_message.reply_text('Redeem cooldown active.');return
   with conn() as c:
    c.execute('BEGIN IMMEDIATE');code=c.execute("SELECT * FROM codes WHERE status='unused' ORDER BY id LIMIT 1").fetchone()
    if not code:await update.effective_message.reply_text('Stock out.');return
    c.execute("UPDATE codes SET status='used',used_by=?,used_at=? WHERE id=? AND status='unused'",(u['id'],now,code['id']));c.execute('UPDATE users SET points=points-?,last_redeem=? WHERE id=?',(cost,now,u['id']))
   await update.effective_message.reply_text(f"Your code: {code['code']}\nRemaining points: {u['points']-cost}")
  async def callback(update:Update,ctx):
   q=update.callback_query;await q.answer();uid=str(q.from_user.id);u=upsert_user(uid,q.from_user.username or '')
   if q.data=='verify':
    ok=True
    for ch in channels():
     try:
      m=await ctx.bot.get_chat_member(ch['chat_id'],int(uid));ok=ok and m.status in ('member','administrator','creator')
     except Exception:ok=False
    if not ok:await q.message.reply_text('Join every channel first.');return
    with conn() as c:
     changed=c.execute('UPDATE users SET verified=1,points=points+1 WHERE id=? AND verified=0',(uid,)).rowcount
     if changed and u['referred_by']:c.execute('UPDATE users SET points=points+1,referrals=referrals+1 WHERE id=? AND banned=0',(u['referred_by'],))
    await menu(q.message.reply_text,uid)
   elif q.data=='points':await q.message.reply_text(f"Balance: {u['points']} | Referrals: {u['referrals']}")
   elif q.data=='refer':await q.message.reply_text(f"https://t.me/{ctx.bot.username}?start={uid}")
   elif q.data=='tasks':
    ctx.args=[]; await q.message.reply_text('Use /tasks to view available tasks.')
   elif q.data=='redeem':await q.message.reply_text('Use /redeem to claim a code.')
   elif q.data=='vp':await vp_start(q,ctx,u)
   elif q.data.startswith('task:'):
    tid=q.data.split(':',1)[1]
    with conn() as c:
     t=c.execute('SELECT * FROM tasks WHERE id=? AND active=1',(tid,)).fetchone();u2=c.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
     done=json.loads(u2['tasks'])
     if not t or tid in done:await q.message.reply_text('Task unavailable or already claimed.');return
     done.append(tid);c.execute('UPDATE users SET tasks=?,points=points+? WHERE id=?',(json.dumps(done),t['points'],uid))
    await q.message.reply_text(f"Task claimed! +{t['points']} points.")
   elif q.data=='vpverify':
    now=int(time.time()*1000);cool=int(setting('vplink_cooldown_seconds','86400'))*1000
    if u['last_vplink'] and now-u['last_vplink']<cool:await q.message.reply_text('VPLink cooldown active.');return
    with conn() as c:
     t=c.execute("SELECT * FROM tokens WHERE user_id=? ORDER BY created DESC LIMIT 1",(uid,)).fetchone()
     if not t or t['status']!='completed' or now-t['created']<15000:await q.message.reply_text('Ad not verified yet.');return
     c.execute("UPDATE tokens SET status='used' WHERE token=? AND status='completed'",(t['token'],));c.execute('UPDATE users SET points=points+?,last_vplink=? WHERE id=?',(int(setting('vplink_points','4')),now,uid))
    await q.message.reply_text('VPLink verified! Points added.')
  async def vp_start(q,ctx,u):
   now=int(time.time()*1000);cool=int(setting('vplink_cooldown_seconds','86400'))*1000
   if u['last_vplink'] and now-u['last_vplink']<cool:await q.message.reply_text('VPLink cooldown active.');return
   tok=f'{u["id"]}_{secrets.token_hex(5)}_{now}'
   with conn() as c:c.execute("INSERT INTO tokens(token,user_id,created,status) VALUES(?,?,?,'pending')",(tok,u['id'],now))
   dest=request_host()+f'/verify.html?token={urllib.parse.quote(tok)}';url=dest;key=setting('vplink_api_key');base=setting('vplink_base_url','https://vplink.in/api')
   if key:
    try:
     req=urllib.request.Request(base+('?&' if '?' in base else '?')+urllib.parse.urlencode({'api':key,'url':dest}),headers={'User-Agent':'Mozilla/5.0'})
     with urllib.request.urlopen(req,timeout=8) as r:
      data=json.loads(r.read().decode());url=data.get('shortenedUrl') or data.get('shorturl') or data.get('url') or dest
    except Exception as e:app.logger.warning('VPLink shorten failed: %s',e)
   await q.message.reply_text('Complete the ad, then verify below.',reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton('Open VPLink Ad',url=url)],[InlineKeyboardButton('Verify VPLink',callback_data='vpverify')]]))
  def request_host():return os.getenv('APP_URL','http://localhost:5000').rstrip('/')
  async def help_cmd(update,ctx):await update.message.reply_text('/start /points /tasks /refer /redeem /help')
  application=Application.builder().token(token).build()
  application.add_handler(CommandHandler('start',start));application.add_handler(CommandHandler('points',points));application.add_handler(CommandHandler('tasks',tasks_cmd));application.add_handler(CommandHandler('refer',refer));application.add_handler(CommandHandler('redeem',redeem));application.add_handler(CommandHandler('help',help_cmd));application.add_handler(CallbackQueryHandler(callback))
  application.run_polling(drop_pending_updates=True, stop_signals=())
 except Exception as e:app.logger.exception('Telegram bot startup failed: %s',e)

init_db()
if os.getenv('BOT_TOKEN') and os.getenv('BOT_AUTOSTART','1')=='1':threading.Thread(target=run_bot,daemon=True).start()
if __name__=='__main__':app.run(host='0.0.0.0',port=int(os.getenv('PORT','5000')))
