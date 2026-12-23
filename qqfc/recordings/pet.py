"""Extract confirmed pet status instances from a single-player 14924 replay.

Input is the folder produced by export_rep. Actor and instance identifiers are
used only for matching in memory. Packet byte offsets refer to private/data.bin.
"""

import argparse
import csv
import json
import struct
from pathlib import Path


def _read_config(data, unit):
    """Find one StartGameFeatureInfo corroborated by an observed FeatureUnit.

    Limit this to the engine-start layout seen in the 14924 sample. A different
    trigger shape or an ambiguous match leaves effect parameters unassigned.
    """
    pos = data.find(unit)
    if pos < 49 or data.find(unit, pos + 1) != -1:
        return None
    cursor = pos + len(unit)

    def read(fmt):
        nonlocal cursor
        fields = struct.unpack_from(">" + fmt, data, cursor)
        cursor += struct.calcsize(">" + fmt)
        return fields

    try:
        read("IiiII")  # game mode, limits and cooldowns
        if read("IIIII") != (1, 0, 1, 1001, 0):
            return None
        (count,) = read("I")
        if not 1 <= count <= 32:
            return None
        effects = []
        for _ in range(count):
            if read("IqIqIII") != (0, 1000, 1, 0, 0, 0, 0):
                return None
            atom, gen_type, gen_arg, end_type, duration, n = read("IIqIqI")
            if n > 32 or (gen_type, gen_arg, end_type) != (0, 0, 0) or duration < -1:
                return None
            args = read("q" * n)
            if read("IIqqB") != (0, 0, 0, 0, 0):
                return None
            effect = dict(
                start_payload_offset=pos,
                trigger_id=1001,
                trigger="VehicleEngineStart",
                atom_id=atom,
                configured_ms=duration,
                params_raw=json.dumps(args),
            )
            if atom == 1005 and n >= 4:
                # SfeaEnhancedExtraVelocity.InitParams, ExtraVelocityType
                flags, kmph, torque, seconds = args[:4]
                effect.update(
                    effect="EnhancedExtraVelocity",
                    boost_mask=flags,
                    boost_types="|".join(
                        name
                        for bit, name in ((1, "N2O"), (4, "AccelRibbon"), (14, "SuperN2O"))
                        if flags & (1 << bit)
                    ),
                    extra_kmph=kmph / 1000,
                    extra_torque=torque / 1000,
                    extra_seconds=seconds / 1000,
                )
            elif atom == 1004 and n == 1:
                effect.update(effect="BoostCollectAutoAdding", auto_power_per_s_raw=args[0])
            effects.append(effect)
        read("IIiI")
        return effects
    except struct.error:
        return None


def _status_list(data):
    # bIsStatusEffct, PvpGameFeatureStatusInfo, bIsStatusAtomEffect.
    # Atom-only messages do not name a status instance to start or close.
    count = struct.unpack_from(">I", data, 74)[0] if data[73] else 0
    if data[73] not in (0, 1) or 79 + 24 * count > len(data):
        raise ValueError("invalid status list")
    return [struct.unpack_from(">qQq", data, 78 + 24 * i) for i in range(count)]


# Local PetShapeCfg and PetLevelUpCfg, not the lightweight header's dwPetID.
PET_NAMES = {27484: "雀焰女王"}
COLUMNS = (
    "pet_id",
    "pet_name",
    "skill_level",
    "feature_id",
    "status_index",
    "start_ms",
    "end_ms",
    "observed_ms",
    "start_packet_offset",
    "end_packet_offset",
    "start_payload_offset",
    "trigger_id",
    "trigger",
    "atom_id",
    "effect",
    "configured_ms",
    "params_raw",
    "boost_mask",
    "boost_types",
    "extra_kmph",
    "extra_torque",
    "extra_seconds",
    "auto_power_per_s_raw",
    "confidence",
)


def export_pet(folder):
    folder = Path(folder)
    private = folder / "private"
    header = json.loads((private / "header.json").read_text(encoding="utf8"))
    supported = (
        header.get("protocol") == 14924
        and header.get("players") == 1
        and header.get("player_uid") is not None
    )
    counts = dict(
        start_packets=0, end_packets=0, empty_status_packets=0, unmatched_ends=0, unparsed_packets=0
    )
    configs, active, rows = {}, {}, []
    start = b""
    if supported:
        with (private / "packets.jsonl").open(encoding="utf8") as packets:
            for line in packets:
                packet = json.loads(line)
                msg = packet["msg_id"]
                if msg == 131:
                    start = bytes.fromhex(packet["payload_hex"])
                if msg not in (3529, 3537):
                    continue
                data = bytes.fromhex(packet["payload_hex"])
                if (
                    len(data) < 79
                    or struct.unpack_from(">II", data, 4) != (14924, len(data))
                    or struct.unpack_from(">H", data, 24)[0] != msg
                ):
                    counts["unparsed_packets"] += 1
                    continue
                uid, source, pet, level, feature = struct.unpack_from(">QIIII", data, 49)
                if uid != header["player_uid"] or source != 2:  # ENMST_PetSkill
                    continue
                unit = data[57:73]
                if unit not in configs:
                    configs[unit] = _read_config(start, unit)
                try:
                    statuses = _status_list(data)
                except (ValueError, struct.error):
                    counts["unparsed_packets"] += 1
                    continue
                counts["start_packets" if msg == 3529 else "end_packets"] += 1
                if not statuses:
                    counts["empty_status_packets"] += 1
                time = packet["elapsed_ms"]
                for index, instance, _ in statuses:
                    key = (uid, unit, index, instance)
                    if msg == 3537:
                        old = active.pop(key, None)
                        if old is None:
                            counts["unmatched_ends"] += 1
                        else:
                            old.update(
                                end_ms=time,
                                observed_ms=time - old["start_ms"],
                                end_packet_offset=packet["offset"],
                            )
                        continue
                    if key in active:
                        continue
                    row = dict(
                        pet_id=pet,
                        pet_name=PET_NAMES.get(pet, ""),
                        skill_level=level,
                        feature_id=feature,
                        status_index=index,
                        start_ms=time,
                        start_packet_offset=packet["offset"],
                        confidence="status_only",
                    )
                    cfg = configs[unit]
                    if cfg and 0 <= index < len(cfg):
                        row.update(cfg[index], confidence="status_and_start_config")
                    active[key] = row
                    rows.append(row)
    summary = dict(
        protocol=header.get("protocol"),
        supported=supported,
        header_pet_id=header.get("pet_id"),
        **counts,
        pet_ids=sorted({r["pet_id"] for r in rows}),
        status_instances=len(rows),
        matched_ends=sum("end_ms" in r for r in rows),
        configured_instances=sum("atom_id" in r for r in rows),
        confidence=(
            "status_and_start_config"
            if rows and all("atom_id" in r for r in rows)
            else "status_only"
            if rows
            else "undetermined"
        ),
        notes="Only explicit pet status instances. Blank end means no matched end. "
        "Configured modifiers are not measurements of realized speed or energy.",
    )
    with (folder / "pet_effects.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    (folder / "pet_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(export_pet(parser.parse_args().folder), indent=2))
