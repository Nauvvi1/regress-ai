"""Start the local UI and fixture API using one portable command."""
import subprocess,sys,time,urllib.request

def main():
    lab=subprocess.Popen([sys.executable,'-m','uvicorn','regressai.demo:app','--host','127.0.0.1','--port','8001'])
    try:
        for _ in range(50):
            if lab.poll() is not None: raise RuntimeError('Demo server failed to start')
            try:
                with urllib.request.urlopen('http://127.0.0.1:8001/v1/health',timeout=.3): break
            except OSError: time.sleep(.2)
        else: raise RuntimeError('Demo server unavailable')
        import uvicorn
        uvicorn.run('regressai.web:app',host='127.0.0.1',port=8000)
    finally:
        lab.terminate(); lab.wait(timeout=10)
if __name__=='__main__': main()
