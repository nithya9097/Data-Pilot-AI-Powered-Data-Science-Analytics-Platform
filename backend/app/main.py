"""Single-user, loopback-only DataPilot server."""
import os
import secrets
import threading
import webbrowser
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,Field
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn
from backend.app.services.analysis import parse,transform,profile,export_csv,calculate,require,LIMIT
from backend.app.services.questions import answer
from backend.app.services.models import train

ROOT=Path(__file__).resolve().parents[2]
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
azure_host = os.getenv("WEBSITE_HOSTNAME", "").strip().lower()
allowed_hosts = ["127.0.0.1", "localhost", "testserver"]
allowed_hosts += [azure_host] if azure_host.endswith(".azurewebsites.net") and "*" not in azure_host else []
app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)
app.mount('/ui',StaticFiles(directory=ROOT/'frontend'/'public'),name='ui')
datasets={}
lock=threading.Lock()

@app.middleware('http')
async def local(request:Request,call_next):
    if request.method=='POST' and request.headers.get('X-DataPilot')!='local':
        return JSONResponse({'detail':'Use the local interface.'},status_code=403)
    response=await call_next(request)
    response.headers['Cache-Control']='no-store'
    response.headers['X-Frame-Options']='DENY'
    response.headers['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'"
    return response

@app.exception_handler(ValueError)
async def invalid(request,exc):
    return JSONResponse({'detail':str(exc)},status_code=400)

@app.get('/')
def index():
    return FileResponse(ROOT/'frontend'/'public'/'index.html')

@app.post('/load')
async def load(request:Request,sample:bool=False):
    if sample:
        raw=(ROOT/'data'/'sample'/'retail_orders.csv').read_bytes()
    else:
        raw=bytearray()
        async for chunk in request.stream():
            require(len(raw)+len(chunk)<=LIMIT,'Choose a CSV under 8 MiB.')
            raw.extend(chunk)
    df=parse(raw)
    key=secrets.token_hex(16)
    with lock:
        if len(datasets)>=5:
            datasets.pop(next(iter(datasets)))
        datasets[key]=df
    return {'key':key,**profile(df)}

class Query(BaseModel):
    key:str
    actions:list[Literal['trim','dedup','median','mode']]=Field(default_factory=list)
    metric:str=''
    group:str=''
    op:str='sum'
    order:str='desc'
    q:str=Field(default='',max_length=500)
    model:str=''
    target:str=''
    features:list[str]=Field(default_factory=list)
    task:str='classification'

@app.post('/run/{job}')
def run(job:str,params:Query):
    with lock:
        source=datasets.get(params.key)
    if source is None:
        raise HTTPException(404,'Session expired. Reload your CSV.')
    if job=='train':
        return train(source,params.target,params.features,params.task)
    df=transform(source,params.actions)
    if job=='profile':
        return profile(df)
    if job=='export':
        return Response(export_csv(df),media_type='text/csv')
    if job=='chart':
        return calculate(df,params.op,params.metric,params.group,params.order,24 if params.order=='key' else 6)
    if job=='ask':
        return answer(df,params.q,params.model)
    raise HTTPException(404,'Unknown job.')

if __name__=='__main__':
    threading.Timer(2,lambda:webbrowser.open('http://127.0.0.1:8765')).start()
    uvicorn.run(app,host='127.0.0.1',port=8765)
