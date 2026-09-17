import pathlib,json,re,statistics
root=pathlib.Path(__file__).resolve().parent
labels=json.loads((root/'labels-old.json').read_text())
new={d['name']:d for d in json.loads((root/'labels.json').read_text())}
def parse(path):
 d={}
 for l in path.read_text().splitlines():
  if l.startswith('shown '):
   name,s=l[6:].split(': ',1);full,also=s.split(' also ');d[name]=(set(full.removeprefix('full ').split(',')),set(also.split(',')))
 return d
for group,labs in [('old',labels),('new',new)]:
 baseline=parse(root/f'baseline-{group}.out');after=parse(root/f'after-{group}.out')
 for kind,data in [('before',baseline),('after',after)]:
  scores=[]
  for name,l in labs.items():
   full,also=data[name];n=set(l['needed']);scores.append((len(n&full)/len(n),len(n&(full|also))/len(n)))
  print(group,kind,len(scores),[round(statistics.mean(x[i] for x in scores),4) for i in (0,1)])
 for name,l in labs.items():
  n=set(l['needed']);lost=(baseline[name][0]-after[name][0])&n;gain=(after[name][0]-baseline[name][0])&n
  if lost:print('LOST',name,sorted(lost))
  if gain:print('GAIN',name,sorted(gain))
