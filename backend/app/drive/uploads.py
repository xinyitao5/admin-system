import hashlib
import os
import tempfile
from uuid import uuid4
from fastapi import APIRouter,Request
from pydantic import BaseModel,Field
from typing import Literal
from sqlalchemy import select
from ..security import Database,CurrentUser
from ..web import ok
from .policy import require,get,collision,unique,name_of,log,fail
from .models import Folder,File,Task
from .storage import storage,S3Storage

router=APIRouter(prefix="/api/drive/tasks")
CHUNK=8*1024*1024
class Start(BaseModel):
    folder:int
    name:str
    size:int=Field(ge=0)
    conflict:Literal["ask","keep","overwrite","skip"]="ask"
class Part(BaseModel):
    sha256:str=Field(pattern="^[0-9a-f]{64}$")

def task_for(db,user,id):
    task=get(db,Task,id)
    if task.owner!=user.id: fail(403,"无权访问上传任务")
    require(db,user,get(db,Folder,task.folder),"upload")
    return task

def length(task,index):
    if index<0 or index>= (task.size+CHUNK-1)//CHUNK: fail(422,"分片编号错误")
    return min(CHUNK,task.size-index*CHUNK)

@router.post("")
def start(body:Start,db:Database,user:CurrentUser):
    folder=get(db,Folder,body.folder)
    require(db,user,folder,"upload")
    if body.size>int(os.getenv("DRIVE_MAX_BYTES",100*1024**3)): fail(413,"超过单文件大小限制")
    if len(db.scalars(select(Task.id).where(Task.owner==user.id).limit(16)).all())>=16: fail(429,"同时最多保留 16 个任务")
    name=name_of(body.name)
    existing=collision(db,folder.id,name)
    replace=None
    if existing:
        if body.conflict=="ask": fail(409,"目录中已有同名项目")
        if body.conflict=="skip": return ok(None)
        if body.conflict=="keep": name=unique(db,folder.id,name)
        else:
            require(db,user,folder,"edit")
            if not isinstance(existing,File): fail(409,"不能覆盖目录")
            replace=existing
    task=Task(id=uuid4().hex,owner=user.id,folder=folder.id,size=body.size,name=name,replace_id=replace.id if replace else None,previous_key=replace.key if replace else None)
    db.add(task); db.commit()
    return ok({"id":task.id,"chunk":CHUNK})

@router.get("/{id}")
def status(id:str,db:Database,user:CurrentUser):
    t=task_for(db,user,id)
    return ok({"parts":{i:p["hash"] for i,p in t.parts.items()},"chunk":CHUNK})

@router.post("/{id}/parts/{index}/direct")
def direct(id:str,index:int,body:Part,db:Database,user:CurrentUser):
    import base64
    t=task_for(db,user,id)
    size=length(t,index)
    provider=storage()
    if not isinstance(provider,S3Storage): return ok(None)
    key=uuid4().hex
    checksum=base64.b64encode(bytes.fromhex(body.sha256)).decode()
    params=dict(**provider.args(key),ContentLength=size,ChecksumSHA256=checksum)
    url=provider.client.generate_presigned_url("put_object",Params=params,ExpiresIn=120)
    t.parts={**t.parts,str(index):dict(key=key,hash=body.sha256,pending=True)}
    db.commit()
    return ok(dict(url=url,checksum=checksum))

@router.put("/{id}/parts/{index}")
async def part(id:str,index:int,request:Request,sha256:str,db:Database,user:CurrentUser):
    t=task_for(db,user,id)
    expected=length(t,index)
    key=uuid4().hex
    with tempfile.TemporaryFile() as tmp:
        n=0; h=hashlib.sha256()
        async for block in request.stream():
            n+=len(block)
            if n>expected: fail(413,"分片过大")
            tmp.write(block); h.update(block)
        if n!=expected or h.hexdigest()!=sha256: fail(422,"分片校验失败")
        tmp.seek(0); storage().put(key,tmp)
    t.parts={**t.parts,str(index):dict(key=key,hash=sha256)}
    db.commit()
    return ok()

@router.post("/{id}/finish")
def finish(id:str,request:Request,db:Database,user:CurrentUser):
    t=task_for(db,user,id)
    existing=collision(db,t.folder,t.name)
    if t.replace_id:
        require(db,user,get(db,Folder,t.folder),"edit")
        if not isinstance(existing,File) or existing.id!=t.replace_id or existing.key!=t.previous_key: fail(409,"覆盖目标已改变，请重新确认")
    elif existing: fail(409,"目录中出现同名项目，请重新选择")
    key=uuid4().hex; whole=hashlib.sha256()
    with tempfile.TemporaryFile() as tmp:
        for i in range((t.size+CHUNK-1)//CHUNK):
            p=t.parts.get(str(i))
            if not p: fail(409,"分片尚未上传完整")
            h=hashlib.sha256(); n=0
            with storage().open(p["key"]) as source:
                while block:=source.read(1024*1024):
                    n+=len(block)
                    if n>length(t,i): fail(422,"分片长度异常")
                    tmp.write(block); h.update(block); whole.update(block)
            if n!=length(t,i) or h.hexdigest()!=p["hash"]: fail(422,"分片完整性校验失败")
        tmp.seek(0); storage().put(key,tmp)
    file=existing or File(parent_id=t.folder,name=t.name)
    file.owner=user.id; file.size=t.size; file.key=key; file.checksum=whole.hexdigest()
    db.add(file); db.delete(t); log(db,user,request,"文件覆盖" if existing else "文件上传",file.name)
    db.commit()
    return ok(file.id)

@router.delete("/{id}")
def cancel(id:str,db:Database,user:CurrentUser):
    t=get(db,Task,id)
    if t.owner!=user.id: fail(403,"无权取消")
    db.delete(t); db.commit()
    return ok()
