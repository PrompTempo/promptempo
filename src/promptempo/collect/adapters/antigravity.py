"""Google Antigravity, its IDE and its CLI (agy): <root>/antigravity[-ide|-cli]/ under ~/.gemini.

conversations/<id>.db  SQLite per conversation. gen_metadata rows are protobuf: field 1.4 holds usage
                       {2: input, 3: output, 5: cache read}, 1.19 the model id, 1.20 a key/value map
                       (last_step_index). steps.metadata field 1 is the step timestamp; step_type 14 is a
                       user prompt, 15 a model response. (Field meanings checked against Antigravity's own
                       transcript totals.)
conversations/<id>.pb  Encrypted conversation (older versions): counted, no token data.
brain/<id>/.system_generated/logs/transcript.jsonl   Readable transcript: prompts and tool calls.
conversation_summaries.db                            Titles and workspaces.
"""
from __future__ import annotations

import os
import re

from ... import paths
from ..base import Adapter, Root
from ..util import clean_project, dicts, first_line, full_path, iso_ts, matches, obj, pb

SUBDIRS = ("antigravity", "antigravity-ide", "antigravity-cli")


def gen_record(data: bytes):
    usage, model, meta = {}, "", {}
    for f, w, v in pb(data):
        if f == 1 and w == 2:
            for f1, w1, v1 in pb(v):
                if f1 == 4 and w1 == 2 and not usage:
                    usage = {f2: v2 for f2, w2, v2 in pb(v1) if w2 == 0}
                elif f1 == 19 and w1 == 2:
                    model = v1.decode("utf-8", "ignore")
                elif f1 == 20 and w1 == 2:
                    kv = {f2: v2 for f2, w2, v2 in pb(v1) if w2 == 2}
                    meta[kv.get(1, b"").decode("utf-8", "ignore")] = kv.get(2, b"").decode("utf-8", "ignore")
    return usage, model, meta


def step_ts(meta: bytes):
    for f, w, v in pb(meta or b""):
        if f == 1 and w == 2:
            for f1, w1, v1 in pb(v):
                if f1 == 1 and w1 == 0 and v1 > 1e9:
                    return float(v1)
    return None


class Antigravity(Adapter):
    id, name, vendor = "antigravity", "Antigravity", "Google"
    patterns = ("antigravity*/conversations/*",)

    def default_roots(self):
        return [Root(paths.HOME / ".gemini")]

    def collect(self, c):
        for root in self.roots(c.cfg):
            for sub in SUBDIRS:
                base = root.path / sub
                if base.is_dir():
                    self.collect_store(c, str(base), root.device, f"{root.label}/{sub}")

    def collect_store(self, c, base, dev, where):
        summ = os.path.join(base, "conversation_summaries.db")
        if os.path.exists(summ):
            self.summaries(c, summ, dev)
        dbs = set()
        for db in matches(base, "conversations", "*.db"):
            cid = os.path.basename(db)[:-3]
            dbs.add(cid)
            self.conversation(c, db, cid, dev, where)
            c.flush()
        for p in matches(base, "conversations", "*.pb"):
            cid = os.path.basename(p)[:-3]
            ch = c.touch_if_changed(p, self.id)
            if ch and cid not in dbs:
                c.sess(self.id, cid, ts=ch["mtime"], title=f"Encrypted conversation {cid[:8]}", rank=0,
                       meta={"encrypted": True, "store": where}, device=dev)
        for t in matches(base, "brain", "*", ".system_generated", "logs", "transcript.jsonl"):
            cid = t.split(os.sep)[-4]        # brain/<cid>/.system_generated/logs/transcript.jsonl
            c.read_lines(t, self.id, lambda b, x: self.transcript_line(c, b, x), {"cid": cid, "device": dev})
        for md in matches(base, "brain", "*", "task.md"):
            with c.changed_file(md, self.id) as data:
                if m := re.search(rb"^#+\s*(.+)$", data or b"", re.M):
                    c.sess(self.id, md.split(os.sep)[-2], title=m.group(1).decode("utf-8", "ignore"), rank=2, device=dev)
        c.flush()

    def summaries(self, c, path, dev):
        with c.changed_db(path, self.id) as (con, _):
            for cid, title, mod, ws in con.execute(
                    "SELECT conversation_id, title, last_modified_time, workspace_uris FROM conversation_summaries") if con else ():
                uri = (ws or "").split(",")[0].split(" ")[0] if ws else None
                c.sess(self.id, cid, ts=iso_ts(mod), project=clean_project(uri), project_path=full_path(uri),
                       title=title or None, rank=3, latest=True, device=dev)

    def conversation(self, c, path, cid, dev, where):
        with c.changed_db(path, self.id) as (con, _):
            if con:
                steps = con.execute("SELECT idx, step_type, metadata FROM steps ORDER BY idx").fetchall()
                gens = con.execute("SELECT idx, data FROM gen_metadata ORDER BY idx").fetchall()
                blob = con.execute("SELECT data FROM trajectory_metadata_blob").fetchone()
                self.steps(c, cid, steps, gens, blob and blob[0], os.path.getmtime(path), dev, where)

    def steps(self, c, cid, steps, gens, blob, saved, dev, where):
        sts, last = {}, None
        for idx, stype, meta in steps:
            ts = step_ts(meta)
            sts[idx] = last = ts or last
            role = "user" if stype == 14 else "assistant" if stype == 15 else "step"
            c.msg(self.id, f"{cid}:s{idx}", cid, sts[idx], role, device=dev)
        project = ppath = None
        if blob:
            m = re.search(rb"file://(/[^\x00-\x20\"']+)", blob)
            if m:
                ppath = m.group(1).decode("utf-8", "ignore")
                project = clean_project(ppath)
            else:
                # no folder: the repository's name from its GitHub address. Nothing else of git is read
                m = re.search(rb"github\.com[/:]([\w.\-]+/[\w.\-]+?)(?:\.git)?[\"\x00-\x20]", blob)
                if m:
                    project = m.group(1).decode()
        c.sess(self.id, cid, ts=None if sts else saved, project=project, project_path=ppath,
               meta={"store": where}, device=dev)
        for idx, data in gens:
            u, model, meta = gen_record(data)
            try:
                si = int(meta.get("last_step_index", ""))
            except ValueError:
                si = None
            ts = sts.get(si) if si is not None else None
            if ts is None:
                prior = [v for k, v in sts.items() if v and (si is None or k <= si)]
                ts = prior[-1] if prior else saved
            c.sess(self.id, cid, ts=ts, device=dev)
            c.usage(self.id, f"{cid}:{idx}", cid, ts, model or "unknown-antigravity", u.get(2), u.get(3), u.get(5), device=dev)

    def transcript_line(self, c, b, ctx):
        if b'"USER_INPUT"' not in b and b'"tool_calls"' not in b:
            return
        d = obj(b)
        if not d:
            return
        cid, dev, ts, si = ctx["cid"], ctx["device"], iso_ts(d.get("created_at")), d.get("step_index")
        if d.get("type") == "USER_INPUT":
            raw = str(d.get("content") or "")
            m = re.search(r"<USER_REQUEST>(.*?)</USER_REQUEST>", raw, re.S)
            typed = (m.group(1) if m else re.sub(r"<[^>]+>", " ", raw)).strip()
            if typed:
                c.sess(self.id, cid, ts=ts, title=first_line(typed), rank=1, device=dev)
            if si is not None:      # same key as the step from the conversation DB; adds the prompt length
                c.msg(self.id, f"{cid}:s{si}", cid, ts, "user", len(typed), device=dev)
        for i, tc in enumerate(dicts(d.get("tool_calls"))):
            c.toolcall(self.id, f"{cid}:{si}:{i}", cid, ts, tc.get("name"), device=dev)
