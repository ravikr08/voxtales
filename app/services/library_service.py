import asyncio,shutil,uuid,os,json
from datetime import datetime,timezone
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from fastapi import HTTPException
from app.models.schemas import AudioFile,LibraryStory
from app.utils.helpers import get_audio_output_dir
def _db():
 u=os.getenv("DATABASE_URL")
 if not u:raise HTTPException(503,"DATABASE_URL is not configured")
 return psycopg.connect(u,row_factory=dict_row)
def init_library_db():
 with _db() as c:c.execute("CREATE TABLE IF NOT EXISTS vox_stories(id TEXT PRIMARY KEY,title TEXT NOT NULL,genre TEXT,language TEXT,text TEXT NOT NULL,created_at TEXT NOT NULL,audio_files JSONB NOT NULL DEFAULT '[]'::jsonb)")
def _now():return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
async def get_all_stories(uid):
 init_library_db()
 with _db() as c:r=c.execute("SELECT * FROM vox_stories ORDER BY created_at DESC").fetchall()
 return [LibraryStory(**x) for x in r]
async def get_story(uid,sid):
 init_library_db()
 with _db() as c:r=c.execute("SELECT * FROM vox_stories WHERE id=%s",(sid,)).fetchone()
 return LibraryStory(**r) if r else None
async def create_story(uid,req):
 init_library_db();s=LibraryStory(id=uuid.uuid4().hex[:16],title=req.title,genre=req.genre,language=req.language,text=req.text,created_at=_now(),audio_files=[])
 with _db() as c:c.execute("INSERT INTO vox_stories(id,title,genre,language,text,created_at) VALUES(%s,%s,%s,%s,%s,%s)",(s.id,s.title,s.genre,s.language,s.text,s.created_at))
 return s
async def delete_story(uid,sid):
 s=await get_story(uid,sid)
 if s:
  with _db() as c:c.execute("DELETE FROM vox_stories WHERE id=%s",(sid,))
 return s
async def add_audio_to_story(uid,sid,audio):
 with _db() as c:r=c.execute("UPDATE vox_stories SET audio_files=audio_files || %s::jsonb WHERE id=%s RETURNING *",(json.dumps([audio.model_dump()]),sid)).fetchone()
 return (LibraryStory(**r),None) if r else (None,None)
async def remove_audio_from_story(uid,sid,aid):
 s=await get_story(uid,sid)
 if not s:return None,None
 removed=next((x for x in s.audio_files if x.id==aid),None);remain=[x.model_dump() for x in s.audio_files if x.id!=aid]
 with _db() as c:r=c.execute("UPDATE vox_stories SET audio_files=%s::jsonb WHERE id=%s RETURNING *",(json.dumps(remain),sid)).fetchone()
 return (LibraryStory(**r),removed) if r else (None,None)
def build_audio_filename(voice,provider,fmt):
 stamp=datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f");safe=lambda s:"".join(c if c.isalnum() or c in '-_' else '_' for c in s)[:32]
 return f"{stamp}_{safe(voice)}_{safe(provider)}.{fmt}"
async def save_audio_file(source_path,voice,provider,model,speed,fmt,uid):
 name=build_audio_filename(voice,provider,fmt);d=get_audio_output_dir()/"shared";d.mkdir(parents=True,exist_ok=True);dest=d/name
 await asyncio.to_thread(shutil.copy2,str(source_path),str(dest))
 return AudioFile(id=uuid.uuid4().hex[:16],filename=name,format=fmt,voice=voice,provider=provider,model=model,speed=speed,size_bytes=dest.stat().st_size,created_at=_now())
