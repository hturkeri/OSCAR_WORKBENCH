"""Read only the small metadata needed by the projector, even with millions of BL vertices."""
import json
def read(path):
    if not path.exists():return {}
    with path.open('r',encoding='utf-8-sig') as f:
        header=[]
        for _ in range(32):
            line=f.readline(16384)
            if not line:break
            if line.lstrip().startswith('"sutunlar":'):
                data=json.loads(''.join(header).rstrip().removesuffix(',')+'}')
                if 'istek' in data and 'yamalar' in data:return data
                break
            header.append(line)
    return json.loads(path.read_text(encoding='utf-8-sig'))
