"""Collect national replays for one course from a ranked feed or the official player."""

import argparse
import csv
import hashlib
import io
import json
import re
import struct
import time
import zipfile
import zlib
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import build_opener

from qqfc import qr, replay
from qqfc.recordings.imports import import_replay
from qqfc.recordings.library import course_names


def source_rows(source):
    """Read an explicit HTTPS export or a local file. Never follow redirects."""
    limit = 4 * 1024**2
    if source.startswith("https://"):
        target = urlsplit(source)
        if not target.hostname or target.username or target.password:
            raise ValueError("无效的榜单来源")
        with build_opener(qr.NoRedirect).open(source, timeout=20) as response:
            blob = response.read(limit + 1)
    else:
        with Path(source).open("rb") as stream:
            blob = stream.read(limit + 1)
    if len(blob) > limit:
        raise ValueError("榜单超过 4 MiB")
    text = blob.decode("utf-8-sig").strip()
    if text.startswith(("[", "{")):
        data = json.loads(text)
        if isinstance(data, dict):
            data = data.get("records")
        if not isinstance(data, list):
            raise ValueError("榜单应是 JSON 数组或包含 records 数组")
        return data
    return list(csv.DictReader(io.StringIO(text)))


def select(rows, mid, channel, day, start, end):
    entries = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("board") != "national_plus":
            continue
        if row.get("channel", channel) != channel or row.get("observed_on", day) != day:
            continue
        if str(row.get("map_id")) != str(mid):
            continue
        raw = row.get("observed_rank", row.get("rank", row.get("Rank")))
        if not raw:
            continue  # Never promote a candidate rank or REP race rank.
        rank = int(str(raw))
        if not start <= rank <= end:
            continue
        score = int(str(row.get("score_ms", row.get("FinishTime"))))
        if rank in entries or score <= 0:
            raise ValueError(f"第 {rank} 名重复或成绩无效，不能混用榜单快照")
        entries[rank] = (score, row)
    if not entries:
        raise ValueError("未找到该日期、渠道、赛道及名次范围的全国榜记录")
    return dict(sorted(entries.items()))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_rep(data):
    if not 0 < len(data) <= qr.LIMIT:
        raise ValueError("录像大小异常")
    raw = replay.unpack(data, 8 * 1024**2)
    return replay.read_header(raw)[1], digest(raw)


def record_url(row):
    url = row.get("RecordUrl") or row.get("record_url") or row.get("szRecordUrl")
    if not isinstance(url, str) or not url:
        raise ValueError("缺少录像链接")
    if url.startswith(("http://gamecenter.qq.com/", "https://gamecenter.qq.com/")):
        return qr.replay_url(url)
    if url.startswith("qsm-"):
        return "https://" + url
    return url


class Collection:
    def __init__(self, root, mid, channel, day):
        self.root, self.mid = root, mid
        self.channel, self.day = channel, day
        self.folder = root / "national" / channel / str(mid) / day
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / "progress.json"
        self.rows = json.loads(self.path.read_text("utf8")) if self.path.exists() else {}

    def original(self, key):
        if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{64}", key):
            raise ValueError("录像摘要无效")
        return self.root / "uploads" / key / "private/original.rep"

    def done(self, rank, fingerprint=None):
        row = self.rows.get(str(rank), {})
        if not row.get("run") or (fingerprint and row.get("source_id") != fingerprint):
            return False
        path = self.original(row["run"])
        return path.is_file() and digest(path.read_bytes()) == row["run"]

    def write(self, rank, **values):
        self.rows[str(rank)] = dict(rank=rank, **values)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.rows, indent=2, ensure_ascii=False), encoding="utf8")
        tmp.replace(self.path)
        print(f"#{rank:03} {values['status']}", flush=True)

    def save(self, rank, score, data, evidence, source_id=None, player=None):
        h, raw_hash = read_rep(data)
        if (
            not score
            or h.get("map_id") != self.mid
            or h.get("score_ms") != score
            or h.get("players") != 1
            or h.get("finish") != 1
            or h.get("lost") != 0
            or (player and str(h.get("player_uid")) != str(player))
        ):
            raise ValueError("录像与榜单不匹配或未完赛")
        if any(
            key != str(rank) and item.get("data_sha256") == raw_hash
            for key, item in self.rows.items()
        ):
            raise ValueError("该录像已对应其他名次")
        key, reused = import_replay(self.root, data)
        self.write(
            rank,
            score_ms=score,
            run=key,
            data_sha256=raw_hash,
            evidence=evidence,
            source_id=source_id,
            status="复用本地录像" if reused else "已导入",
        )

    def fetch(self, entries):
        failures = 0
        last = None
        for rank, (score, row) in entries.items():
            try:
                key = row.get("run")
                url = None if key else record_url(row)
                player = row.get("player_uid") or row.get("PlayerUID")
                fingerprint = digest(json.dumps([score, player, key, url]).encode())
                if self.done(rank, fingerprint):
                    continue
                if key:
                    data = self.original(key).read_bytes()
                    if digest(data) != key:
                        raise ValueError("录像摘要不符")
                else:
                    if last is not None:
                        time.sleep(max(0, 1 - (time.monotonic() - last)))
                    last = time.monotonic()
                    data = qr.fetch_record(url)
                self.save(rank, score, data, "local" if key else "https", fingerprint, player)
            except (
                ValueError,
                OSError,
                zipfile.BadZipFile,
                struct.error,
                KeyError,
                IndexError,
                zlib.error,
                EOFError,
                OverflowError,
                RuntimeError,
            ) as e:
                failures += 1
                message = (
                    str(e)
                    if type(e) is ValueError and re.match("[一-龥]", str(e))
                    else "读取或解析失败"
                )
                if self.done(rank):
                    print(f"#{rank:03} {message}，保留上次成功记录")
                else:
                    self.write(rank, status=message)
        return failures

    def report(self):
        verified = {n for n in range(1, 101) if self.done(n)}
        report = dict(
            map_id=self.mid,
            board="national_plus",
            channel=self.channel,
            observed_on=self.day,
            collected=len(verified),
            missing=sorted(set(range(1, 101)) - verified),
        )
        (self.folder / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf8")
        print(f"全国榜已收集 {len(verified)}/100 · {self.folder}")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("map", help="赛道名称或 ID")
    cli.add_argument("--exports", type=Path, default=Path("exports"))
    cli.add_argument("--channel", choices=("qq", "wechat"), default="qq")
    cli.add_argument("--day", type=date.fromisoformat, default=date.today())
    cli.add_argument("--start", type=int, default=1)
    cli.add_argument("--end", type=int, default=100)
    cli.add_argument("--serial", help="安卓模拟器序列号")
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--list", help="全国榜 CSV、JSON 或已获授权的 HTTPS 清单地址")
    action.add_argument("--preview", action="store_true", help="只识别当前全国榜页面")
    action.add_argument("--play", action="store_true", help="备用模式，使用模拟器免费回放")
    opts = cli.parse_args()
    if not 1 <= opts.start <= opts.end <= 100:
        cli.error("名次范围必须在 1 到 100 之间")
    names = course_names(opts.exports)
    ids = [i for i, name in names.items() if name == opts.map]
    if opts.map.isdecimal():
        ids = [int(opts.map)]
    if len(ids) != 1:
        cli.error("未找到唯一的赛道，请使用地图 ID")
    mid = ids[0]
    day = opts.day.isoformat()
    c = Collection(opts.exports, mid, opts.channel, day)
    try:
        if opts.list:
            entries = select(source_rows(opts.list), mid, opts.channel, day, opts.start, opts.end)
            return int(bool(c.fetch(entries)))
        from qqfc.leaderboard.rank_player import collect

        if mid not in names or opts.day != date.today():
            cli.error("模拟器模式需要本地赛道名称表和当天日期")
        return collect(c, names[mid], opts)
    except (ValueError, RuntimeError, ImportError, OSError) as exc:
        cli.error(
            str(exc) if type(exc) in (ValueError, RuntimeError, ImportError) else "输入或连接失败"
        )
    finally:
        if not opts.preview:
            c.report()


if __name__ == "__main__":
    raise SystemExit(main())
