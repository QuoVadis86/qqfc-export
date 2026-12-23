"""Standalone data plot of a replay in the game's XZ coordinate plane."""

import json

from qqfc.recordings.track import csv_in


def render(folder, cfg):
    rows = csv_in(folder / "race_with_track.csv")
    points = cfg["TrackPointDataList"]
    positions = {p["PointID"]: (-p["Position"]["z"], -p["Position"]["x"]) for p in points}

    def pt(i):
        return "%.2f %.2f" % positions[i]

    roads = "".join("M" + pt(p["PointID"]) + "L" + pt(k) for p in points for k in p["Children"])
    race = " ".join("%.2f,%.2f" % (-float(r["z"]), -float(r["x"])) for r in rows)
    marks = "".join(
        '<circle cx="%.2f" cy="%.2f" r="26"/>' % positions[p["PointID"]]
        for p in points
        if len(p["Children"]) > 1
    )
    values = [
        [
            int(r["time_ms"]),
            -float(r["z"]),
            -float(r["x"]),
            int(r["checkpoint"]),
            int(r["map_checkpoint"]),
            int(r["curve_id"]),
            float(r["speed_kmh_est"]),
            float(r["left_width_signed"]),
            float(r["right_width_signed"]),
            float(r["height_delta"]),
            int(r["key_drift"]),
            int(r["state_drifting"]),
            int("27484/327484/1" in r["pet_status_ids"]),
            int("27484/327484/0" in r["pet_status_ids"]),
        ]
        for r in rows
    ]
    page = (
        HTML.replace("ROADS", roads)
        .replace("RACE", race)
        .replace("MARKS", marks)
        .replace("VALUES", json.dumps(values))
    )
    (folder / "track.html").write_text(page, encoding="utf8")


HTML = """<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>天工水城 · 轨迹与技能</title>
<style>
body{background:#0c1724;color:#edf4fc;font:16px system-ui,'Microsoft YaHei';max-width:1150px;margin:5vh auto;padding:0 4%;font-variant-numeric:tabular-nums}
header,section,footer{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap}
h1{font-size:clamp(25px,3vw,38px);margin:8px 0}small,p,footer{color:#abc0d5;line-height:1.75}
svg{width:100%;padding:25px 0;touch-action:pan-y;cursor:crosshair}
section{padding:20px 0;border-block:1px solid #2a4052}
b{display:block;font-size:20px;margin:6px 0}strong{color:#52e5cf}
input{width:100%;accent-color:#52e5cf;cursor:pointer;margin:16px 0}
#clock{font-size:26px;color:#52e5cf}button{font:inherit;cursor:pointer;border-radius:7px;color:#dae8f3;background:#223649;border:1px solid #40566b;padding:7px 12px}button:hover{color:#52e5cf}
#status{color:#f9ce80}footer{font-size:14px;margin-top:20px}
</style>
<header><div><small>地图 206　／　赛道数据核对</small><h1>天工水城 · 轨迹与技能</h1></div>
<div><span style="color:#91a4bd">━ 赛道参考线</span>　<strong>━ 玩家轨迹</strong>　<span style="color:#ffc76f">○ 分岔口</span></div></header>
<svg id="plot" viewBox="-3870 -875 5100 1220" aria-label="天工水城俯视轨迹，向左为正 Z，向上为正 X">
<path d="ROADS" stroke="#607992" stroke-width="22" fill="none" stroke-linecap="round"/>
<polyline points="RACE" stroke="#52e5cf" stroke-width="9" fill="none" stroke-linejoin="round"/>
<g fill="none" stroke="#ffc76f" stroke-width="8">MARKS</g>
<circle id="dot" r="33" fill="#ff935a" stroke="white" stroke-width="10"/>
</svg>
<header><b id="clock"></b><div><button data-t="120">起步</button> <button data-t="5135">自动集气结束</button>
<button data-t="30111">氮气强化结束</button></div></header>
<input type="range" min="0" id="slider" aria-label="按快照浏览时间">
<section id="info"></section>
<p id="status"></p><p>雀焰女王在 0.120 秒启动尾挂增强，未匹配到结束消息。上方显示的两项限时效果以回放消息为准。时间跳转取目标时刻之后的首条快照。</p>
<footer>点击轨迹或拖动时间轴。空间匹配采用最近的三维赛道点，图中仅投影 X 和 Z。路宽来自赛道配置，不能视为实际碰撞边界。</footer>
<script>
const data=VALUES, el=id=>document.getElementById(id), slider=el('slider');
slider.max=data.length-1;
function draw(i){
 slider.value=i;
 const [ms,z,x,cp,near,curve,speed,left,right,dy,press,drift,energy,nitro]=data[i];
 el('dot').setAttribute('cx',z);el('dot').setAttribute('cy',x);
 el('clock').textContent=(ms/1000).toFixed(3)+' s　/　84.510 s';
 el('info').innerHTML=[['检查点 · 录像 / 匹配',cp+' / '+near],['参考线',curve?'分支 '+curve:'主线'],['估算速度',speed.toFixed(1)+' km/h'],['左 / 右宽',Math.abs(left).toFixed(1)+' / '+right.toFixed(1)],['相对高度',dy.toFixed(1)],['漂移键 / 漂移状态',(press?'按下':'松开')+' / '+(drift?'是':'否')]].map(([a,b])=>'<div><small>'+a+'</small><b>'+b+'</b></div>').join('');
 el('status').textContent='自动集气　'+(energy?'生效':'未生效')+'　　　氮气强化　'+(nitro?'生效':'未生效');
}
slider.oninput=()=>draw(+slider.value);
for (const b of document.querySelectorAll('button')) b.onclick=()=>draw(data.findIndex(r=>r[0]>=+b.dataset.t));
el('plot').onclick=e=>{
 const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(el('plot').getScreenCTM().inverse());
 let score=Infinity,idx=0;data.forEach(([t,z,x],i)=>{let d=Math.hypot(z-p.x,x-p.y);if(d<score){score=d;idx=i}});draw(idx)
};
draw(40);
</script></html>"""
