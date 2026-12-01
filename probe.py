import subprocess,sys
r=subprocess.run([sys.executable,"sportisti_jutro.py"],capture_output=True,text=True); print(r.stdout); print(r.stderr[-3000:])
r=subprocess.run([sys.executable,"sportisti_jutro.py","--nadji","Vasilije Micic"],capture_output=True,text=True); print(r.stdout, r.stderr[-1000:])
