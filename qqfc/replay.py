"""Offline QQSpeedMobile replay exporter. Python 3.10+, standard library only."""

import argparse
import csv
import hashlib
import io
import json
import math
import statistics
import struct
import zipfile
from collections import Counter
from pathlib import Path

from qqfc import MOVEMENT_PROTOCOLS
from qqfc.recordings.nitro import export_nitro
from qqfc.recordings.pet import export_pet
from qqfc.recordings.skills import write_skills
from qqfc.recordings.track import match

MAGIC = b"QQSpeedMobile\0"
PACKET = struct.Struct(">HII")
MOVE = struct.Struct(">QIQIHHQQIIHHHHBBHH")
MSG = {
    131: "start",
    3017: "countdown",
    3019: "transfer",
    3043: "finish",
    3045: "result",
    3055: "merge_transfer",
    3529: "feature_start",
    3537: "feature_end",
    5693: "ecu_energy",
    5695: "active_feature",
    7757: "behavior",
    9621: "display_info",
}
KEYS = {
    "left": (1,),
    "right": (2,),
    "prop1": (3, 4),
    "prop2": (5, 6),
    "mini": (7, 8),
    "brake": (9, 10),
    "reset": (11, 12),
    "drift": (13, 14),
    "side_drift": (15,),
    "rear_view": (16,),
}
STATES = {
    0: "car_collision",
    1: "wall_collision",
    2: "airborne",
    3: "transpose_overlay",
    4: "mini",
    5: "super_start",
    6: "position_sync",
    7: "game_end_stop",
    8: "n2o",
    9: "acc_overlay",
    10: "love_n2o",
    11: "friction_overlay",
    12: "ex_max_vel",
    13: "ex_dynamic",
    14: "drifting",
    15: "leaping",
    16: "damaged",
    17: "magnet",
    18: "yaw_vortex",
    30: "slider",
}
BOOSTS = (
    "none n2o mini air accel_ribbon decel_ribbon accel_prop decel_prop overlap "
    "dual start landing super_start low_friction super_n2o lovers_n2o passive_mini "
    "accel_vortex dynamic_accel_ribbon leave_water"
).split()


def vector(word):
    # NssDataCompress.Bits64ToVec3, normal maps. High 21 bits first.
    return tuple(signed_decimal((word >> shift) & 0x1FFFFF, 20) for shift in (42, 21, 0))


def signed_decimal(word, sign):
    mag = word & ((1 << sign) - 1)
    return (-1 if word >> sign else 1) * ((mag >> 7) * 100 + (mag & 127)) / 100


def milli(word):
    return (-1 if word & 32768 else 1) * (((word >> 10) & 31) + (word & 1023) / 1000)


def decode_move(a):
    (
        pos,
        rot,
        vel,
        gravity,
        yaw,
        pick,
        acc,
        steering,
        keys,
        flags,
        top,
        reset,
        power,
        seq,
        lap,
        skill,
        cp,
        lag,
    ) = MOVE.unpack_from(a, 34)
    x, y, z = vector(pos)
    vx, vy, vz = vector(vel)
    r = dict(
        seq=seq,
        lap=lap,
        checkpoint=cp,
        x=x,
        y=y,
        z=z,
        vx=vx,
        vy=vy,
        vz=vz,
        speed=round(math.hypot(vx, vy, vz), 5),
        speed_kmh_est=round(3.6 * math.hypot(vx, vy, vz), 3),
        rot_x_deg=rot >> 18 & 511,
        rot_y_deg=rot >> 9 & 511,
        rot_z_deg=rot & 511,
        yaw_rate=signed_decimal(yaw, 15),
        power_raw=power,
        top_mps_raw=top,
        reset_count=reset,
        dazzle_skill=skill,
        lag_distance_raw=lag,
        pick_dist_raw=pick,
    )
    r.update({"key_" + k: int(any(keys & (1 << bit) for bit in bits)) for k, bits in KEYS.items()})
    r.update({"state_" + k: flags >> bit & 1 for bit, k in STATES.items()})
    r.update({"key_bit_" + str(i): keys >> i & 1 for i in range(32)})
    r.update(
        pick_height=milli(pick),
        gravity_x_deg=gravity >> 18 & 511,
        gravity_y_deg=gravity >> 9 & 511,
        gravity_z_deg=gravity & 511,
    )
    for name, word in (("acc", acc), ("steering", steering)):
        r.update({name + "_" + str(i): v for i, v in enumerate(vector(word))})
    # Hex avoids rounding 64-bit packed values in spreadsheet viewers.
    for k, v in dict(
        pos=pos,
        rot=rot,
        linvel=vel,
        ext_gravity=gravity,
        angvel_yaw=yaw,
        acceleration=acc,
        steering=steering,
        keys=keys,
        state=flags,
    ).items():
        r[k + "_hex"] = hex(v)
    return r


def read_header(b):
    if not b.startswith(MAGIC):
        raise ValueError("不是已识别的 QQSpeedMobile 回放")
    version, length = struct.unpack_from(">II", b, 14)
    end = 22 + length
    if end > len(b):
        raise ValueError("描述区被截断")
    h = dict(protocol=version, description_bytes=length)
    if version in MOVEMENT_PROTOCOLS and length >= 44:
        mark, inst, map_id, mode, race, play, uid, count = struct.unpack_from(">QQIBBBQB", b, 22)
        h.update(
            video_mark=mark,
            instance=inst,
            map_id=map_id,
            match_type=mode,
            race_type=race,
            game_play=play,
            recorder_uid=uid,
            players=count,
        )
        if count == 1 and length >= 67:
            player, olen = struct.unpack_from(">QI", b, 54)
            i = 66 + olen
            if i + 13 > end:
                raise ValueError("描述区玩家字段越界")
            client, proto, start, nlen = struct.unpack_from(">IIBI", b, i)
            j = i + 13 + nlen
            if j + 10 > end:
                raise ValueError("描述区名字字段越界")
            team, ptype, rank, score, lost, finish, mvp = struct.unpack_from(">BBBIBBB", b, j)
            h.update(
                player_uid=player,
                open_id=b[66:i].rstrip(b"\0").decode("utf8", "replace"),
                name=b[i + 13 : j].rstrip(b"\0").decode("utf8", "replace"),
                client=client,
                player_protocol=proto,
                start_index=start,
                team=team,
                player_type=ptype,
                rank=rank,
                score_ms=score,
                lost=lost,
                finish=finish,
                mvp=mvp,
                remaining_hex=b[j + 10 : end].hex(),
            )
            if version in (14924, 15327) and end - j == 31:
                car, level, path, pet, ai, support = struct.unpack_from(">IIIIBI", b, j + 10)
                h.update(
                    car_id=car,
                    car_level=level,
                    car_path=path,
                    pet_id=pet,
                    ai_type=ai,
                    support_version=support,
                )
    return end, h


def records(b, pos):
    while pos < len(b):
        if len(b) - pos < PACKET.size:
            raise ValueError(f"包头截断 @{pos}")
        msg, ms, size = PACKET.unpack_from(b, pos)
        end = pos + PACKET.size + size
        if end > len(b):
            raise ValueError(f"包体截断 @{pos}")
        yield dict(
            offset=pos,
            msg_id=msg,
            kind=MSG.get(msg, "unknown"),
            elapsed_ms=ms,
            length=size,
            payload_hex=b[pos + 10 : end].hex(),
        )
        pos = end


def decode_transfer(a, players, packet):
    if len(a) < 34:
        return None
    (length,) = struct.unpack_from(">H", a)
    sub, mid, count, uid, time, typ = struct.unpack_from(">BHBQIH", a, 16)
    if length != len(a) or mid != 3019 or count != 1:
        return None
    r = dict(
        player=players.setdefault(uid, len(players) + 1),
        time_ms=time,
        elapsed_ms=packet["elapsed_ms"],
        offset=packet["offset"],
    )
    if (sub, typ, len(a)) == (6, 3, 100):
        r.update(decode_move(a))
        return "move", r
    if (sub, typ) == (2, 2) and len(a) >= 40:
        event, size = struct.unpack_from(">HI", a, 34)
        if size != len(a) - 40:
            return None
        if event == 11:
            r.update(event_id=event, payload_size=size)
            return "collision", r
        if event == 1 and size == 8:
            t, bits = struct.unpack_from("<fI", a, 40)
            r.update(event_id=event, event_time_s=t, extra_velocity_hex=hex(bits))
            r.update({"boost_" + k: bits >> i & 1 for i, k in enumerate(BOOSTS) if i})
            return "boost", r
    return None


def decode_control(a, kind):
    """Only parse known prefixes. Keep the rest of each structure verbatim."""
    if len(a) < 49:
        return {}
    ver, length, uid, session, msg, seq, time, rtt, flags, server = struct.unpack_from(
        ">IIQIHHQIBQ", a, 4
    )
    if length != len(a) or MSG.get(msg) != kind:
        return {}
    result = dict(
        protocol=ver,
        length=length,
        uid=uid,
        session=session,
        msg_id=msg,
        seq=seq,
        time=time,
        rtt=rtt,
        flags=flags,
        server_time=server,
    )
    pos = 49
    if kind == "countdown" and len(a) in (77, 79):
        start, left, behind, left2, ntp = struct.unpack_from(">QIQII", a, pos)
        result.update(
            start=start,
            start_left_ms=left,
            start_behind=behind,
            start_left_behind_ms=left2,
            use_ntp=ntp,
        )
        pos += 28
    if kind == "finish" and len(a) >= 67:
        player, rank, score, record, best_lap = struct.unpack_from(">QBIBI", a, pos)
        result.update(
            player_uid=player, rank=rank, score_ms=score, new_record=record, best_lap_ms=best_lap
        )
        pos += 18
    if kind == "ecu_energy" and len(a) == 69:
        _, before, after, total = struct.unpack_from(">QIII", a, pos)
        result.update(before=before, after=after, total=total)
        pos += 20
    if kind == "active_feature" and len(a) == 73:
        _, uses, lifetime, feature, status = struct.unpack_from(">QIiII", a, pos)
        result.update(uses=uses, lifetime_ms=lifetime, feature_id=feature, status_index=status)
        pos += 24
    if kind == "behavior" and len(a) >= 93:
        num, entity, stamp, op, typ, inst, proto, size = struct.unpack_from(">IQQIIQII", a, pos)
        if num == 1 and len(a) == 93 + size:
            result.update(
                entity=entity,
                timestamp=stamp,
                operation=op,
                behavior_type=typ,
                instance=inst,
                version=proto,
                payload_size=size,
            )
            pos += 44
    if kind == "result" and len(a) >= 56:
        logic, sub, map_id, count = struct.unpack_from(">BBIB", a, pos)
        result.update(logic=logic, subtype=sub, map_id=map_id, player_count=count)
        pos += 7
    result.update(remaining_offset=pos, remaining_hex=a[pos:].hex())
    return result


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


def write_csv(path, rows):
    if rows:
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


def rebuild(folder):
    header = json.loads((folder / "header.json").read_text(encoding="utf8"))
    data = bytearray.fromhex(header["raw_hex"])
    with (folder / "packets.jsonl").open(encoding="utf8") as f:
        for line in f:
            p = json.loads(line)
            body = bytes.fromhex(p["payload_hex"])
            if len(data) != p["offset"] or len(body) != p["length"]:
                raise ValueError("包长或偏移校验失败")
            data.extend(PACKET.pack(p["msg_id"], p["elapsed_ms"], len(body)))
            data.extend(body)
    return data


def export(source, folder):
    return export_bytes(source.read_bytes(), folder)


def unpack(original, limit=256 * 1024**2):
    if zipfile.is_zipfile(io.BytesIO(original)):
        with zipfile.ZipFile(io.BytesIO(original)) as z:
            if z.namelist().count("data") != 1 or z.getinfo("data").file_size > limit:
                raise ValueError(f"需要唯一的 data 文件，解压后不超过 {limit // 1024**2} MiB")
            return z.read("data")
    if len(original) > limit:
        raise ValueError("未压缩的影子文件过大")
    return original


def export_bytes(original, folder, *, maps=None, web=False):
    b = unpack(original, 8 * 1024**2 if web else 256 * 1024**2)
    pos, header = read_header(b)
    folder.mkdir(parents=True, exist_ok=False)
    private = folder / "private"
    private.mkdir()
    (private / "original.rep").write_bytes(original)
    (private / "data.bin").write_bytes(b)
    write_json(private / "header.json", dict(raw_hex=b[:pos].hex(), **header))
    profile = header.get("players") == 1 and header.get("player_protocol") == header["protocol"]
    if web and not profile:
        raise ValueError(f"暂不支持该协议或多人录像（协议 {header['protocol']}），请使用单人影子")
    moves, events, index, players = [], [], [], {}
    extra = {"collision": [], "ecu_energy": [], "active_feature": [], "behavior": []}
    checks = {}
    finish = {}
    result = {}
    last = {}
    with (private / "packets.jsonl").open("w", encoding="utf8") as f:
        for p in records(b, pos):
            if web and (len(index) >= 50000 or len(moves) >= 30000):
                raise ValueError("超出页面解析上限，请使用命令行处理长录像")
            a = bytes.fromhex(p["payload_hex"])
            if profile and p["msg_id"] == 3019:
                decoded = decode_transfer(a, players, p)
                if decoded:
                    kind, r = decoded
                    p["kind"] = kind
                    r["after_score"] = (
                        int(r["time_ms"] > header["score_ms"]) if header["score_ms"] else None
                    )
                    if kind == "move":
                        if header["protocol"] == 14924:
                            r["power_1000"] = round((r["power_raw"] >> 8) * 1000 / 255, 3)
                            r["power_low_byte"] = r["power_raw"] & 255
                        prev = last.get(r["player"])
                        r["dt_ms"] = r["time_ms"] - prev["time_ms"] if prev else None
                        r["seq_gap"] = (r["seq"] - prev["seq"] - 1) % 65536 if prev else None
                        last[r["player"]] = r
                        moves.append(r)
                    elif kind == "boost":
                        events.append(r)
                    else:
                        extra[kind].append(r)
            if p["kind"] in ("start", "countdown", "result", "finish"):
                (private / (str(p["offset"]) + "_" + p["kind"] + ".bin")).write_bytes(a)
            if profile and p["msg_id"] not in (3019, 3055):
                fields = p["fields"] = decode_control(a, p["kind"])
                if p["kind"] == "finish":
                    finish = fields
                    checks["finish_score_ms"] = fields.get("score_ms")
                if p["kind"] == "result":
                    result = fields
                    checks["result_map_id"] = fields.get("map_id")
                if p["kind"] in extra:
                    cols = {
                        "ecu_energy": ["before", "after", "total"],
                        "active_feature": ["uses", "lifetime_ms", "feature_id", "status_index"],
                        "behavior": ["operation", "behavior_type", "version", "payload_size"],
                    }
                    extra[p["kind"]].append(
                        dict(
                            elapsed_ms=p["elapsed_ms"],
                            offset=p["offset"],
                            **{k: fields.get(k) for k in cols[p["kind"]]},
                        )
                    )
            f.write(json.dumps(p) + "\n")
            index.append({k: v for k, v in p.items() if k not in ("payload_hex", "fields")})
    if rebuild(private) != b:
        raise ValueError("还原数据与源文件不一致")
    write_csv(folder / "packets.csv", index)
    write_csv(folder / "frames.csv", moves)
    write_csv(folder / "events.csv", events)
    for kind, rows in extra.items():
        write_csv(folder / (kind + ".csv"), rows)
    summary = {k: header.get(k) for k in ("protocol", "map_id", "score_ms", "players")}
    summary.update(checks)
    summary.update(
        data_bytes=len(b),
        data_sha256=hashlib.sha256(b).hexdigest(),
        source_sha256=hashlib.sha256(original).hexdigest(),
        byte_exact=True,
        packets=len(index),
        counts=dict(Counter(p["kind"] for p in index)),
    )
    if moves:
        dt = [x["dt_ms"] for x in moves if x["dt_ms"] is not None]
        summary.update(
            first_ms=moves[0]["time_ms"],
            last_ms=moves[-1]["time_ms"],
            sequence_breaks=sum(bool(x["seq_gap"]) for x in moves),
            key_samples={k: sum(x["key_" + k] for x in moves) for k in KEYS},
        )
        if dt:
            summary["interval_ms"] = [min(dt), statistics.median(dt), max(dt)]
        race = [r for r in moves if r["after_score"] == 0]
        summary["race_frames"] = len(race)
        write_csv(folder / "race_frames.csv", race)
        if profile and header["protocol"] in MOVEMENT_PROTOCOLS:
            write_skills(folder, race)
            export_nitro(folder, race, events)
    if not moves or summary["counts"].get("transfer"):
        summary["warning"] = "有未识别的记录或协议，仅保留原始包的部分不能用于训练。"
    if header["protocol"] == 15327 and (
        not header.get("score_ms")
        or header.get("finish") != 1
        or header.get("lost") != 0
        or "car_id" not in header
        or checks.get("finish_score_ms") != header["score_ms"]
        or checks.get("result_map_id") != header["map_id"]
        or set(players) != {header.get("player_uid")}
        or finish.get("player_uid") != header.get("player_uid")
        or result.get("player_count") != 1
        or any(p.get("protocol") != 15327 for p in (finish, result))
    ):
        summary["warning"] = "15327 单人录像未通过描述区、冲线与结算核对，禁止训练。"
    if profile and header["protocol"] == 14924:
        summary["pet"] = export_pet(folder)
    write_json(folder / "summary.json", summary)
    config = (
        (maps if maps is not None else Path.cwd() / "exports" / "maps")
        / str(summary["map_id"])
        / "config.json"
    )
    if summary.get("race_frames") and config.is_file() and summary["players"] == 1:
        summary["track"] = match(folder, json.loads(config.read_text(encoding="utf8")))
        write_json(folder / "summary.json", summary)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path, help="新输出目录")
    args = parser.parse_args()
    try:
        print(json.dumps(export(args.source, args.out), ensure_ascii=False, indent=2))
    except (ValueError, OSError, struct.error, zipfile.BadZipFile) as e:
        parser.error(str(e))
