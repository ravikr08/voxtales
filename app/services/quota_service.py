import os,uuid
from datetime import datetime,timedelta,timezone
import psycopg
from psycopg.rows import dict_row
from fastapi import HTTPException
TOKEN_LIMIT=1500
VIDEO_GENERATION_LIMIT=5
MAX_ACTIVE_GENERATIONS=3
def db():
 u=os.getenv("DATABASE_URL")
 if not u:raise HTTPException(503,"DATABASE_URL is not configured")
 return psycopg.connect(u,row_factory=dict_row)
def init_db():
 with db() as c:
  c.execute("CREATE TABLE IF NOT EXISTS vox_usage(id SMALLINT PRIMARY KEY DEFAULT 1 CHECK(id=1),tokens_used INT NOT NULL DEFAULT 0,tokens_reserved INT NOT NULL DEFAULT 0,active_jobs INT NOT NULL DEFAULT 0,stories_generated INT NOT NULL DEFAULT 0,narrations_generated INT NOT NULL DEFAULT 0,video_generations_used INT NOT NULL DEFAULT 0)")
  c.execute("INSERT INTO vox_usage(id) VALUES(1) ON CONFLICT DO NOTHING")
  c.execute("CREATE TABLE IF NOT EXISTS vox_reservations(id TEXT PRIMARY KEY,amount INT NOT NULL,status TEXT NOT NULL,created_at TIMESTAMPTZ NOT NULL,expires_at TIMESTAMPTZ NOT NULL)")
  c.execute("CREATE TABLE IF NOT EXISTS vox_rate_limits(action TEXT PRIMARY KEY,window_start BIGINT NOT NULL,count INT NOT NULL)")
def get_user_stats(uid="shared"):
 init_db()
 with db() as c:
  c.execute("UPDATE vox_reservations SET status='expired' WHERE status='active' AND expires_at<now()")
  c.execute("UPDATE vox_usage SET tokens_reserved=(SELECT COALESCE(sum(amount),0) FROM vox_reservations WHERE status='active'),active_jobs=(SELECT count(*) FROM vox_reservations WHERE status='active') WHERE id=1")
  d=c.execute("SELECT * FROM vox_usage WHERE id=1").fetchone()
 return {"uid":"shared","username":"Shared access","tokens_used":d["tokens_used"],"tokens_limit":1500,"tokens_remaining":max(0,1500-d["tokens_used"]-d["tokens_reserved"]),"stories_generated":d["stories_generated"],"narrations_generated":d["narrations_generated"],"video_generations_used":d["video_generations_used"],"video_generations_limit":5,"video_generations_remaining":max(0,5-d["video_generations_used"])}
def enforce_rate_limit(uid,action,*,limit,window_seconds):
 init_db();n=int(datetime.now(timezone.utc).timestamp());w=n//window_seconds*window_seconds
 with db() as c:
  r=c.execute("SELECT * FROM vox_rate_limits WHERE action=%s FOR UPDATE",(action,)).fetchone();count=r["count"]+1 if r and r["window_start"]==w else 1
  if count>limit:raise HTTPException(429,"Rate limit exceeded. Try again shortly.")
  c.execute("INSERT INTO vox_rate_limits VALUES(%s,%s,%s) ON CONFLICT(action) DO UPDATE SET window_start=EXCLUDED.window_start,count=EXCLUDED.count",(action,w,count))
def reserve_video_generation(uid):
 init_db()
 with db() as c:
  r=c.execute("UPDATE vox_usage SET video_generations_used=video_generations_used+1 WHERE id=1 AND video_generations_used<5 RETURNING video_generations_used").fetchone()
  if not r:raise HTTPException(429,"Shared lifetime video generation limit reached")
  return r["video_generations_used"]
def increment_counters(uid,*,stories=0,narrations=0):
 init_db()
 with db() as c:c.execute("UPDATE vox_usage SET stories_generated=stories_generated+%s,narrations_generated=narrations_generated+%s WHERE id=1",(stories,narrations))
def reserve_tokens(uid,amount):
 init_db();amount=max(0,int(amount))
 if not amount:raise HTTPException(429,"Shared 1,500-token allowance used.")
 rid=uuid.uuid4().hex;now=datetime.now(timezone.utc)
 with db() as c:
  u=c.execute("SELECT * FROM vox_usage WHERE id=1 FOR UPDATE").fetchone()
  c.execute("UPDATE vox_reservations SET status='expired' WHERE status='active' AND expires_at<%s",(now,))
  a=c.execute("SELECT COALESCE(sum(amount),0) reserved,count(*) jobs FROM vox_reservations WHERE status='active'").fetchone()
  if a["jobs"]>=3:raise HTTPException(429,"Too many active generation jobs.")
  if u["tokens_used"]+a["reserved"]+amount>1500:raise HTTPException(429,{"message":"Shared usage limit reached","tokens_remaining":max(0,1500-u["tokens_used"]-a["reserved"])})
  c.execute("INSERT INTO vox_reservations VALUES(%s,%s,'active',%s,%s)",(rid,amount,now,now+timedelta(hours=2)))
  c.execute("UPDATE vox_usage SET tokens_reserved=%s,active_jobs=%s WHERE id=1",(a["reserved"]+amount,a["jobs"]+1))
 return rid
def settle_tokens(uid,rid,actual):
 init_db()
 with db() as c:
  u=c.execute("SELECT * FROM vox_usage WHERE id=1 FOR UPDATE").fetchone()
  r=c.execute("SELECT * FROM vox_reservations WHERE id=%s FOR UPDATE",(rid,)).fetchone()
  if not r or r["status"]!="active":raise HTTPException(409,"Reservation inactive")
  charge=min(max(0,int(actual)),r["amount"],max(0,1500-u["tokens_used"]))
  c.execute("UPDATE vox_reservations SET status='settled' WHERE id=%s",(rid,))
  c.execute("UPDATE vox_usage SET tokens_used=tokens_used+%s,tokens_reserved=GREATEST(0,tokens_reserved-%s),active_jobs=GREATEST(0,active_jobs-1) WHERE id=1",(charge,r["amount"]))
 return charge
def release_tokens(uid,rid):
 init_db()
 with db() as c:
  c.execute("SELECT * FROM vox_usage WHERE id=1 FOR UPDATE")
  r=c.execute("SELECT * FROM vox_reservations WHERE id=%s FOR UPDATE",(rid,)).fetchone()
  if not r or r["status"]!="active":return
  c.execute("UPDATE vox_reservations SET status='released' WHERE id=%s",(rid,))
  c.execute("UPDATE vox_usage SET tokens_reserved=GREATEST(0,tokens_reserved-%s),active_jobs=GREATEST(0,active_jobs-1) WHERE id=1",(r["amount"],))
