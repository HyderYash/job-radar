import asyncio, time, logging
from collections import defaultdict
from urllib.parse import urlsplit
import httpx

log=logging.getLogger('radar')
class Network:
    def __init__(self,client):
        self.client=client;self.locks=defaultdict(asyncio.Lock);self.last={};self.blocked={};self.sem=asyncio.Semaphore(8)
    async def get(self,url,params=None,as_json=True):
        host=urlsplit(url).netloc
        async with self.locks[host],self.sem:
            if self.blocked.get(host,0)>time.monotonic():raise RuntimeError('source cooling down after throttling')
            await asyncio.sleep(max(0,1.2-(time.monotonic()-self.last.get(host,0))))
            for attempt in range(2):
                try:
                    r=await self.client.get(url,params=params)
                    self.last[host]=time.monotonic()
                    if r.status_code in (403,429):
                        try: retry=max(120,float(r.headers.get('Retry-After','300')))
                        except ValueError: retry=300
                        self.blocked[host]=time.monotonic()+retry
                    r.raise_for_status()
                    if len(r.content)>12_000_000:raise ValueError('response too large')
                    return r.json() if as_json else r.text
                except (httpx.TimeoutException,httpx.NetworkError,httpx.HTTPStatusError) as e:
                    self.last[host]=time.monotonic()
                    if attempt or (isinstance(e,httpx.HTTPStatusError) and e.response.status_code<500):raise
                    await asyncio.sleep(2)
    async def search(self,url,q,page=1,freshness=None):
        params={'q':q,'format':'json','language':'en','pageno':page}
        if freshness:params['time_range']=freshness
        data=await self.get(url,params)
        if not isinstance(data.get('results'),list):raise ValueError('missing results array')
        return data['results'],data.get('unresponsive_engines',[])
