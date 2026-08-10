import urllib.request
import json
import os

repos_url = 'https://api.github.com/users/mountopjh/repos?per_page=100'
req = urllib.request.Request(repos_url, headers={'User-Agent': 'Mozilla/5.0'})

with urllib.request.urlopen(req) as resp:
    repos_data = json.loads(resp.read().decode('utf-8'))

print(f"Total repos found: {len(repos_data)}")

result = []
for repo in repos_data:
    name = repo['name']
    desc = repo['description'] or ''
    topics = repo.get('topics', [])
    lang = repo.get('language') or ''
    stars = repo.get('stargazers_count', 0)
    size = repo.get('size', 0)
    html_url = repo['html_url']
    default_branch = repo.get('default_branch', 'main')
    
    contents = []
    contents_url = f"https://api.github.com/repos/mountopjh/{name}/contents"
    try:
        req_c = urllib.request.Request(contents_url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req_c) as resp_c:
            items = json.loads(resp_c.read().decode('utf-8'))
            if isinstance(items, list):
                contents = [i['name'] for i in items]
    except Exception as e:
        contents = [f"Error: {e}"]
        
    result.append({
        'name': name,
        'description': desc,
        'topics': topics,
        'language': lang,
        'size_kb': size,
        'url': html_url,
        'contents': contents
    })
    print(f"-> {name} ({lang}): {desc} | Files: {contents[:5]}")

with open('repos_summary.json', 'w', encoding='utf-8') as f:
    json.dump(result, f, ensure_ascii=False, indent=2)
print("Saved repos_summary.json successfully.")
