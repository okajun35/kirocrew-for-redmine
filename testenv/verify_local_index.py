#!/usr/bin/env python3
"""V-22（subproject_id=* と「既定で子プロジェクトのチケットを表示」）と V-23 後半（コメント追加で updated_on が変わるか）の検証"""
import json, subprocess, sys, time, urllib.request, urllib.error

def api(base, key, method, path, body=None):
    req = urllib.request.Request(base + path, method=method)
    req.add_header("X-Redmine-API-Key", key); req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, json.dumps(body).encode() if body is not None else None) as r:
            raw = r.read(); return r.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        return e.code, (e.read() or b"")[:300].decode("utf-8", "replace")

def setting(container, value):
    subprocess.run(["docker", "exec", "-e", "RAILS_ENV=production", container, "bundle", "exec", "rails", "runner",
                    f"Setting.display_subprojects_issues='{value}'; puts Setting.display_subprojects_issues?"],
                   check=True, capture_output=True)

def total(base, key, q):
    st, b = api(base, key, "GET", f"/issues.json?limit=1&status_id=*&{q}")
    return b.get("total_count") if st == 200 else f"HTTP {st}"

def run(container, base, key):
    st, ver = api(base, key, "GET", "/users/current.json")
    print(f"== {container} {base}")
    tr = api(base, key, "GET", "/trackers.json")[1]["trackers"][0]["id"]
    tag = str(int(time.time()))
    p = api(base, key, "POST", "/projects.json", {"project": {"name": f"V22 parent {tag}", "identifier": f"v22p{tag}", "tracker_ids": [tr]}})[1]["project"]
    c = api(base, key, "POST", "/projects.json", {"project": {"name": f"V22 child {tag}", "identifier": f"v22c{tag}", "parent_id": p["id"], "tracker_ids": [tr]}})[1]["project"]
    g = api(base, key, "POST", "/projects.json", {"project": {"name": f"V22 grandchild {tag}", "identifier": f"v22g{tag}", "parent_id": c["id"], "tracker_ids": [tr]}})[1]["project"]
    for pid, n in ((p["id"], 2), (c["id"], 3), (g["id"], 4)):
        for i in range(n):
            api(base, key, "POST", "/issues.json", {"issue": {"project_id": pid, "tracker_id": tr, "subject": f"v22 {pid}-{i}"}})
    print("  期待値: 親 2 / 子 3 / 孫 4（合計 9）")
    for val in ("1", "0"):
        setting(container, val)
        print(f"  display_subprojects_issues={val}: "
              f"指定なし={total(base, key, f'project_id={p['id']}')} "
              f"subproject_id=*={total(base, key, f'project_id={p['id']}&subproject_id=*')} "
              f"subproject_id=!*={total(base, key, f'project_id={p['id']}&subproject_id=!*')} "
              f"差分条件つき={total(base, key, f'project_id={p['id']}&subproject_id=*&updated_on=%3E%3D2000-01-01T00:00:00Z')}")
    setting(container, "1")
    # V-23 後半
    st, b = api(base, key, "POST", "/issues.json", {"issue": {"project_id": p["id"], "tracker_id": tr, "subject": "v23 note"}})
    iid = b["issue"]["id"]
    before = api(base, key, "GET", f"/issues/{iid}.json")[1]["issue"]["updated_on"]
    time.sleep(2)
    st, _ = api(base, key, "PUT", f"/issues/{iid}.json", {"issue": {"notes": "コメントだけ追加"}})
    after = api(base, key, "GET", f"/issues/{iid}.json")[1]["issue"]["updated_on"]
    time.sleep(2)
    st2, _ = api(base, key, "PUT", f"/issues/{iid}.json", {"issue": {"notes": "非公開コメント", "private_notes": True}})
    after2 = api(base, key, "GET", f"/issues/{iid}.json")[1]["issue"]["updated_on"]
    hit = total(base, key, f"issue_id={iid}&updated_on=%3E%3D{after2}")
    print(f"  V-23 #{iid}: 作成直後 {before} → コメント追加(PUT {st}) {after} → 非公開コメント(PUT {st2}) {after2}; updated_on>={after2} で {hit} 件")

if __name__ == "__main__":
    # 引数: 鍵ファイル（key-<container>.txt）を置いたディレクトリ。既定は ../redmine-board-testenv
    import os
    os.chdir(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "redmine-board-testenv"))
    for container, port, f in (("rb-redmine51", 18081, "key-rb-redmine51.txt"), ("rb-redmine6", 18082, "key-rb-redmine6.txt")):
        key = [l for l in open(f) if l.startswith("KEY=")][0].strip()[4:]
        base = f"http://localhost:{port}"
        info = subprocess.run(["docker", "exec", container, "sh", "-c", "grep -E 'MAJOR|MINOR|TINY' lib/redmine/version.rb | head -3"], capture_output=True, text=True).stdout.split()
        print("version:", " ".join(info))
        run(container, base, key)
