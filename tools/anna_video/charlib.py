"""Aasha Anna mascot: SVG generator for head (expression x mouth x eyes) and body (pose)."""

STYLES = {
    "classic": dict(
        label="Classic Anna", skin="#c98b5a", skin2="#a8693d", hair="#1c1714", grey="#a3a3a3",
        brow="#1c1714", stache="#1c1714", hairstyle="classic", glasses="round", stache_style="thick",
        outfit="white_towel"),
    "professor": dict(
        label="Professor Anna", skin="#d9a273", skin2="#b47c4f", hair="#e5e7eb", grey="#e5e7eb",
        brow="#d1d5db", stache="#d1d5db", hairstyle="bald", glasses="square", stache_style="neat",
        outfit="vest_bowtie"),
    "filmy": dict(
        label="Filmy Anna", skin="#b9784a", skin2="#93572e", hair="#141110", grey="#141110",
        brow="#141110", stache="#141110", hairstyle="puff", glasses="shades_up", stache_style="handlebar",
        outfit="print_chain"),
}
EXPRESSIONS = ["neutral", "happy", "laugh", "worried", "shocked", "smug"]
MOUTHS = ["rest", "M", "S", "A", "E", "O"]
INK = "#2a1a12"
HEAD_W, HEAD_H = 600, 700
BODY_W, BODY_H = 1000, 1100


def _svg(w, h, inner, defs=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'<defs>{defs}</defs>{inner}</svg>')


# ---------------------------------------------------------------- head parts
def _hair_back(s):
    if s["hairstyle"] == "puff":
        circles = "".join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{s["hair"]}"/>' for x, y, r in [
            (190, 190, 62), (250, 130, 70), (320, 115, 74), (390, 140, 66), (430, 200, 55), (160, 250, 45),
            (445, 255, 42)])
        return circles
    return ""


def _hair_front(s):
    h, g = s["hair"], s["grey"]
    if s["hairstyle"] == "classic":
        return (f'<path d="M142,305 C128,170 205,92 300,92 C395,92 472,170 458,305 C450,250 432,222 410,206 '
                f'C385,186 352,170 300,176 C250,170 214,186 190,206 C168,222 150,250 142,305 Z" fill="{h}"/>'
                f'<path d="M142,305 C138,270 140,245 150,228 C156,250 158,275 156,300 Z" fill="{g}"/>'
                f'<path d="M458,305 C462,270 460,245 450,228 C444,250 442,275 444,300 Z" fill="{g}"/>'
                f'<path d="M230,120 C270,105 330,105 370,120" stroke="#3b302a" stroke-width="5" fill="none" '
                f'stroke-linecap="round" opacity=".6"/>')
    if s["hairstyle"] == "bald":
        tuft = lambda x, d: (f'<path d="M{x},330 C{x-14*d},300 {x-22*d},270 {x-6*d},240 C{x+2*d},222 {x+18*d},226 '
                             f'{x+24*d},238 C{x+30*d},228 {x+44*d},236 {x+40*d},254 L{x+30*d},330 Z" fill="{h}" '
                             f'stroke="#9ca3af" stroke-width="3"/>')
        return (tuft(140, 1) + tuft(460, -1) +
                '<ellipse cx="250" cy="165" rx="48" ry="22" fill="#fff" opacity=".35" transform="rotate(-20 250 165)"/>')
    if s["hairstyle"] == "puff":
        return (f'<path d="M145,300 C135,200 200,150 260,160 C300,140 360,150 400,175 C440,200 462,240 455,300 '
                f'C440,250 410,225 370,220 C330,232 290,215 250,222 C200,225 165,250 145,300 Z" fill="{h}"/>'
                ''
                '<circle cx="250" cy="185" r="40" fill="#1f2937" stroke="#f59e0b" stroke-width="6" '
                'transform="rotate(-6 300 180)"/><circle cx="352" cy="175" r="40" fill="#1f2937" '
                'stroke="#f59e0b" stroke-width="6" transform="rotate(-6 300 180)"/>'
                '<path d="M232,170 L248,162" stroke="#fff" stroke-width="6" stroke-linecap="round" opacity=".6"/>')
    return ""


def _eyes(expr, eyes):
    L, R, Y = 245, 355, 322
    out = []
    for i, cx in enumerate((L, R)):
        closed = eyes == "closed" or expr == "laugh" or (expr == "smug" and i == 0)
        if closed:
            if expr == "laugh":
                out.append(f'<path d="M{cx-26},{Y+6} Q{cx},{Y-22} {cx+26},{Y+6}" stroke="{INK}" stroke-width="8" '
                           'fill="none" stroke-linecap="round"/>')
            else:
                out.append(f'<path d="M{cx-27},{Y+2} Q{cx},{Y+16} {cx+27},{Y+2}" stroke="{INK}" stroke-width="7" '
                           'fill="none" stroke-linecap="round"/>')
            continue
        rx, ry, pr, dx, dy = 29, 25, 13, 0, 2
        if expr == "shocked":
            rx, ry, pr = 33, 36, 8
        elif expr == "happy":
            ry = 21
        elif expr == "worried":
            dx, dy = -5, 6
        elif expr == "smug":
            ry, dx = 18, 6
        out.append(f'<ellipse cx="{cx}" cy="{Y}" rx="{rx}" ry="{ry}" fill="#fff" stroke="{INK}" stroke-width="5"/>')
        out.append(f'<circle cx="{cx+dx}" cy="{Y+dy}" r="{pr}" fill="{INK}"/>')
        out.append(f'<circle cx="{cx+dx+4}" cy="{Y+dy-5}" r="{max(3, pr//3)}" fill="#fff"/>')
        if expr == "smug":  # half lid
            out.append(f'<path d="M{cx-31},{Y-2} L{cx+31},{Y-2}" stroke="{INK}" stroke-width="6" stroke-linecap="round"/>')
        if expr == "happy":  # cheek push
            out.append(f'<path d="M{cx-28},{Y+18} Q{cx},{Y+6} {cx+28},{Y+18}" fill="none" stroke="{INK}" '
                       'stroke-width="4" opacity=".5"/>')
    return "".join(out)


def _brows(s, expr):
    c = s["brow"]
    w = 15 if s["hairstyle"] != "bald" else 13
    shapes = {
        "neutral": ("M207,272 Q245,258 285,266", "M315,266 Q355,258 393,272"),
        "happy": ("M207,262 Q245,236 285,252", "M315,252 Q355,236 393,262"),
        "laugh": ("M207,258 Q245,232 285,248", "M315,248 Q355,232 393,258"),
        "worried": ("M207,276 Q250,266 285,246", "M315,246 Q350,266 393,276"),
        "shocked": ("M207,240 Q245,212 285,232", "M315,232 Q355,212 393,240"),
        "smug": ("M207,276 Q245,270 285,274", "M315,256 Q355,228 393,250"),
    }[expr]
    return "".join(f'<path d="{d}" stroke="{c}" stroke-width="{w}" fill="none" stroke-linecap="round"/>' for d in shapes)


def _glasses(s):
    g = s["glasses"]
    if g == "round":
        return ('<g fill="none" stroke="#b8860b" stroke-width="6">'
                '<circle cx="245" cy="322" r="47"/><circle cx="355" cy="322" r="47"/>'
                '<path d="M292,318 Q300,308 308,318"/><path d="M198,315 L140,300"/><path d="M402,315 L460,300"/></g>'
                '<path d="M220,295 L236,286" stroke="#fff" stroke-width="5" stroke-linecap="round" opacity=".7"/>'
                '<path d="M330,295 L346,286" stroke="#fff" stroke-width="5" stroke-linecap="round" opacity=".7"/>')
    if g == "square":
        return ('<g fill="none" stroke="#111" stroke-width="11" stroke-linejoin="round">'
                '<rect x="193" y="285" width="104" height="78" rx="16"/><rect x="303" y="285" width="104" height="78" rx="16"/>'
                '<path d="M297,310 L303,310"/><path d="M193,305 L142,296"/><path d="M407,305 L458,296"/></g>'
                '<path d="M212,300 L230,292" stroke="#fff" stroke-width="5" stroke-linecap="round" opacity=".6"/>')
    return ""


def _mustache(s):
    c = s["stache"]
    st = s["stache_style"]
    if st == "thick":
        return (f'<path d="M300,416 C270,400 224,404 200,440 C222,452 268,448 300,436 C332,448 378,452 400,440 '
                f'C376,404 330,400 300,416 Z" fill="{c}"/>')
    if st == "handlebar":
        return (f'<path d="M300,414 C268,398 230,404 212,430 C200,446 180,446 172,428 C168,446 188,462 214,452 '
                f'C240,446 272,444 300,434 C328,444 360,446 386,452 C412,462 432,446 428,428 C420,446 400,446 388,430 '
                f'C370,404 332,398 300,414 Z" fill="{c}"/>')
    return (f'<path d="M300,420 C276,408 240,414 232,436 C256,442 282,440 300,432 C318,440 344,442 368,436 '
            f'C360,414 324,408 300,420 Z" fill="{c}" stroke="#9ca3af" stroke-width="2"/>')


def _mouth(expr, m):
    cy = 466
    dark, tongue = "#4a1414", "#e2626b"
    if m == "rest":
        if expr in ("happy", "laugh"):
            m = "E" if expr == "laugh" else None
            if m is None:
                return (f'<path d="M258,{cy-6} Q300,{cy+26} 342,{cy-6}" stroke="{INK}" stroke-width="7" fill="none" '
                        'stroke-linecap="round"/>')
        elif expr == "worried":
            return (f'<path d="M266,{cy+12} Q300,{cy-6} 334,{cy+12}" stroke="{INK}" stroke-width="7" fill="none" '
                    'stroke-linecap="round"/>')
        elif expr == "shocked":
            m = "O"
        elif expr == "smug":
            return (f'<path d="M266,{cy+4} Q300,{cy+12} 340,{cy-10}" stroke="{INK}" stroke-width="7" fill="none" '
                    'stroke-linecap="round"/>')
        else:
            return (f'<path d="M264,{cy} Q300,{cy+14} 336,{cy}" stroke="{INK}" stroke-width="7" fill="none" '
                    'stroke-linecap="round"/>')
    if m == "M":
        return (f'<path d="M266,{cy+2} Q300,{cy+8} 334,{cy+2}" stroke="{INK}" stroke-width="9" fill="none" '
                'stroke-linecap="round"/>')
    if m == "O":
        rx, ry = (20, 26) if expr != "shocked" else (22, 32)
        return (f'<ellipse cx="300" cy="{cy+10}" rx="{rx}" ry="{ry}" fill="{dark}" stroke="{INK}" stroke-width="6"/>'
                f'<ellipse cx="300" cy="{cy+24}" rx="{rx-8}" ry="8" fill="{tongue}"/>')
    w, h = {"S": (26, 12), "A": (36, 30), "E": (44, 20)}[m]
    curve = -4 if expr == "worried" else 2
    top = cy - 4
    path = f'M{300-w},{top} Q300,{top+curve} {300+w},{top} Q300,{top+2*h+8} {300-w},{top} Z'
    teeth = ""
    if m in ("A", "E"):
        teeth = (f'<clipPath id="mc"><path d="{path}"/></clipPath><g clip-path="url(#mc)">'
                 f'<rect x="{300-w}" y="{top-4}" width="{2*w}" height="{10 if m == "A" else 12}" fill="#fff"/>'
                 f'<ellipse cx="300" cy="{top+2*h}" rx="{w*0.6}" ry="{h*0.55}" fill="{tongue}"/></g>')
    return f'<path d="{path}" fill="{dark}"/>{teeth}<path d="{path}" fill="none" stroke="{INK}" stroke-width="6" stroke-linejoin="round"/>'


def head_svg(style, expr="neutral", mouth="rest", eyes="open"):
    s = STYLES[style]
    face = ('M300,128 C402,128 466,200 466,318 C466,430 420,540 300,566 C180,540 134,430 134,318 '
            'C134,200 198,128 300,128 Z')
    parts = [_hair_back(s)]
    # ears
    for cx in (136, 464):
        parts.append(f'<ellipse cx="{cx}" cy="345" rx="28" ry="44" fill="{s["skin"]}" stroke="{INK}" stroke-width="5"/>')
        parts.append(f'<ellipse cx="{cx}" cy="345" rx="12" ry="24" fill="{s["skin2"]}"/>')
    parts.append(f'<path d="{face}" fill="{s["skin"]}" stroke="{INK}" stroke-width="6"/>')
    # soft shading on lower face
    parts.append(f'<clipPath id="fc"><path d="{face}"/></clipPath><g clip-path="url(#fc)">'
                 f'<ellipse cx="300" cy="610" rx="200" ry="120" fill="{s["skin2"]}" opacity=".35"/></g>')
    parts.append(_hair_front(s))
    if expr == "worried":
        parts.append(f'<path d="M250,200 Q300,190 350,200 M262,218 Q300,210 338,218" stroke="{s["skin2"]}" '
                     'stroke-width="5" fill="none" stroke-linecap="round"/>')
    if expr in ("happy", "laugh"):
        parts.append('<ellipse cx="205" cy="405" rx="30" ry="18" fill="#ff6b81" opacity=".35"/>'
                     '<ellipse cx="395" cy="405" rx="30" ry="18" fill="#ff6b81" opacity=".35"/>')
    parts.append(_eyes(expr, eyes))
    parts.append(_brows(s, expr))
    # nose
    parts.append(f'<path d="M288,338 C284,368 262,382 268,400 C276,418 324,418 332,400 C338,382 316,368 312,338" '
                 f'fill="{s["skin2"]}" stroke="{INK}" stroke-width="5" stroke-linejoin="round"/>'
                 f'<ellipse cx="287" cy="402" rx="7" ry="5" fill="{INK}" opacity=".6"/>'
                 f'<ellipse cx="313" cy="402" rx="7" ry="5" fill="{INK}" opacity=".6"/>')
    # smile lines
    parts.append(f'<path d="M250,398 Q236,440 252,478 M350,398 Q364,440 348,478" stroke="{s["skin2"]}" '
                 'stroke-width="5" fill="none" stroke-linecap="round" opacity=".8"/>')
    parts.append(_mouth(expr, mouth))
    parts.append(_mustache(s))
    parts.append(f'<path d="M282,538 Q300,546 318,538" stroke="{s["skin2"]}" stroke-width="5" fill="none" '
                 'stroke-linecap="round"/>')
    parts.append(_glasses(s))
    if expr == "worried":
        parts.append('<path d="M462,230 C452,250 446,262 452,272 C458,282 474,280 476,268 C478,258 470,246 462,230 Z" '
                     'fill="#7dd3fc" stroke="#0284c7" stroke-width="3"/>')
    if expr == "shocked":
        parts.append('<g stroke="#facc15" stroke-width="8" stroke-linecap="round">'
                     '<path d="M110,160 L80,130"/><path d="M95,215 L55,205"/><path d="M490,160 L520,130"/>'
                     '<path d="M505,215 L545,205"/></g>')
    return _svg(HEAD_W, HEAD_H, "".join(parts))


# ---------------------------------------------------------------- body
def _arm(sh, el, wr, sleeve, skin, half=True):
    (x0, y0), (x1, y1), (x2, y2) = sh, el, wr
    if half:  # half sleeve: sleeve covers upper arm only
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        return (f'<path d="M{x0},{y0} L{x1},{y1} L{x2},{y2}" stroke="{INK}" stroke-width="72" fill="none" '
                f'stroke-linecap="round" stroke-linejoin="round"/>'
                f'<path d="M{x0},{y0} L{x1},{y1} L{x2},{y2}" stroke="{skin}" stroke-width="60" fill="none" '
                f'stroke-linecap="round" stroke-linejoin="round"/>'
                f'<path d="M{x0},{y0} L{mx},{my}" stroke="{INK}" stroke-width="92" stroke-linecap="round"/>'
                f'<path d="M{x0},{y0} L{mx},{my}" stroke="{sleeve}" stroke-width="80" stroke-linecap="round"/>')
    return (f'<path d="M{x0},{y0} L{x1},{y1} L{x2},{y2}" stroke="{INK}" stroke-width="86" fill="none" '
            f'stroke-linecap="round" stroke-linejoin="round"/>'
            f'<path d="M{x0},{y0} L{x1},{y1} L{x2},{y2}" stroke="{sleeve}" stroke-width="74" fill="none" '
            f'stroke-linecap="round" stroke-linejoin="round"/>')


def _hand(x, y, skin, kind="fist", flip=1):
    base = f'<circle cx="{x}" cy="{y}" r="44" fill="{skin}" stroke="{INK}" stroke-width="6"/>'
    if kind == "point":
        return (f'<rect x="{x-14}" y="{y-120}" width="30" height="100" rx="15" fill="{skin}" stroke="{INK}" '
                f'stroke-width="6"/>' + base +
                f'<path d="M{x-30},{y-8} Q{x},{y+4} {x+30},{y-8}" stroke="{INK}" stroke-width="4" fill="none" opacity=".5"/>')
    if kind == "palm":
        return (f'<ellipse cx="{x}" cy="{y}" rx="56" ry="34" fill="{skin}" stroke="{INK}" stroke-width="6"/>'
                f'<path d="M{x-40*flip},{y-10} L{x-70*flip},{y-40}" stroke="{INK}" stroke-width="30" stroke-linecap="round"/>'
                f'<path d="M{x-40*flip},{y-10} L{x-70*flip},{y-40}" stroke="{skin}" stroke-width="18" stroke-linecap="round"/>')
    return base


def _chai(x, y):
    return (f'<g transform="translate({x},{y})">'
            '<path d="M-38,-70 L38,-70 L30,40 L-30,40 Z" fill="#e0f2fe" fill-opacity=".55" stroke="#2a1a12" stroke-width="6"/>'
            '<path d="M-35,-45 L35,-45 L30,38 L-30,38 Z" fill="#b5651d"/>'
            '<ellipse cx="0" cy="-45" rx="35" ry="7" fill="#f5deb3"/>'
            '<path d="M-38,-70 L38,-70" stroke="#2a1a12" stroke-width="6"/>'
            '<g stroke="#ffffff" stroke-width="6" fill="none" stroke-linecap="round" opacity=".8">'
            '<path d="M-14,-90 C-24,-110 -4,-120 -14,-140"/><path d="M12,-92 C2,-112 22,-122 12,-142"/></g></g>')


def body_svg(style, pose="chai"):
    s = STYLES[style]
    skin = s["skin"]
    outfit = s["outfit"]
    defs = ('<pattern id="check" width="40" height="40" patternUnits="userSpaceOnUse">'
            '<rect width="40" height="40" fill="#fff"/><rect width="20" height="40" fill="#dc2626" opacity=".75"/>'
            '<rect width="40" height="20" fill="#dc2626" opacity=".5"/></pattern>'
            '<pattern id="print" width="70" height="70" patternUnits="userSpaceOnUse">'
            '<rect width="70" height="70" fill="#f97316"/><circle cx="18" cy="18" r="10" fill="#fde047"/>'
            '<circle cx="52" cy="50" r="12" fill="#14b8a6"/><path d="M45,12 l10,10" stroke="#7c2d12" stroke-width="5"/></pattern>')
    shirt = {"white_towel": "#f8f8f2", "vest_bowtie": "#93c5fd", "print_chain": "url(#print)"}[outfit]
    sleeve = {"white_towel": "#f8f8f2", "vest_bowtie": "#93c5fd", "print_chain": "#f97316"}[outfit]
    torso = 'M250,1100 C240,640 270,470 380,420 L620,420 C730,470 760,640 750,1100 Z'
    parts = []
    # neck
    parts.append(f'<path d="M440,300 L440,450 L560,450 L560,300 Z" fill="{s["skin2"]}" stroke="{INK}" stroke-width="6"/>')
    parts.append(f'<path d="{torso}" fill="{shirt}" stroke="{INK}" stroke-width="7"/>')
    if outfit == "white_towel":
        parts.append('<path d="M440,420 L500,520 L560,420 L590,430 L540,560 L500,540 L460,560 L410,430 Z" '
                     f'fill="#fff" stroke="{INK}" stroke-width="5"/>')
        parts.append(f'<path d="M500,540 L500,1100" stroke="{INK}" stroke-width="4" opacity=".4"/>')
        parts.append(''.join(f'<circle cx="500" cy="{y}" r="7" fill="#d4d4d4" stroke="{INK}" stroke-width="2"/>'
                             for y in (600, 700, 800, 900)))
        parts.append(f'<rect x="560" y="620" width="110" height="110" rx="8" fill="none" stroke="{INK}" '
                     'stroke-width="4" opacity=".5"/><rect x="580" y="590" width="14" height="80" rx="5" fill="#1d4ed8"/>'
                     '<rect x="606" y="600" width="12" height="70" rx="5" fill="#dc2626"/>')
        # towel over right shoulder (viewer's right)
        parts.append(f'<path d="M560,420 C640,410 720,450 740,520 L760,860 L660,880 L640,560 C620,500 590,470 560,460 Z" '
                     f'fill="url(#check)" stroke="{INK}" stroke-width="6"/>')
    elif outfit == "vest_bowtie":
        parts.append('<path d="M300,560 C300,500 340,460 400,440 L500,640 L600,440 C660,460 700,500 700,560 L720,1100 '
                     f'L280,1100 Z" fill="#d97706" stroke="{INK}" stroke-width="6"/>')
        parts.append(f'<path d="M500,640 L500,1100" stroke="{INK}" stroke-width="4" opacity=".5"/>')
        parts.append(''.join(f'<circle cx="525" cy="{y}" r="9" fill="#78350f"/>' for y in (720, 820, 920)))
        parts.append('<path d="M440,420 L500,470 L560,420 L575,440 L500,500 L425,440 Z" fill="#fff" '
                     f'stroke="{INK}" stroke-width="5"/>')
        parts.append(f'<path d="M500,470 L440,440 L440,500 Z M500,470 L560,440 L560,500 Z" fill="#dc2626" '
                     f'stroke="{INK}" stroke-width="5" stroke-linejoin="round"/><circle cx="500" cy="470" r="14" '
                     f'fill="#b91c1c" stroke="{INK}" stroke-width="5"/>')
    else:
        parts.append(f'<path d="M430,420 L500,560 L570,420" fill="{s["skin2"]}" stroke="{INK}" stroke-width="6"/>')
        parts.append('<path d="M450,440 Q500,560 550,440" stroke="#fbbf24" stroke-width="10" fill="none"/>'
                     '<circle cx="500" cy="545" r="16" fill="#fbbf24" stroke="#92400e" stroke-width="4"/>')
        parts.append(f'<path d="M430,420 L470,520 L400,470 Z M570,420 L530,520 L600,470 Z" fill="#fde047" '
                     f'stroke="{INK}" stroke-width="5"/>')
    half = outfit != "vest_bowtie"
    if pose == "chai":
        parts.append(_arm((320, 520), (250, 800), (420, 720), sleeve, skin, half))
        parts.append(_chai(430, 690))
        parts.append(_hand(420, 730, skin))
        parts.append(_arm((680, 520), (740, 760), (720, 960), sleeve, skin, half))
        parts.append(_hand(720, 960, skin))
    elif pose == "point":
        parts.append(_arm((320, 510), (180, 420), (170, 230), sleeve, skin, half))
        parts.append(_hand(170, 230, skin, "point"))
        parts.append(_arm((680, 520), (740, 760), (720, 960), sleeve, skin, half))
        parts.append(_hand(720, 960, skin))
    elif pose == "shrug":
        parts.append(_arm((320, 520), (210, 740), (110, 640), sleeve, skin, half))
        parts.append(_hand(100, 610, skin, "palm", 1))
        parts.append(_arm((680, 520), (790, 740), (890, 640), sleeve, skin, half))
        parts.append(_hand(900, 610, skin, "palm", -1))
    elif pose == "cheer":
        parts.append(_arm((320, 510), (190, 380), (240, 200), sleeve, skin, half))
        parts.append(_hand(240, 200, skin))
        parts.append(_arm((680, 510), (810, 380), (760, 200), sleeve, skin, half))
        parts.append(_hand(760, 200, skin))
    return _svg(BODY_W, BODY_H, "".join(parts), defs)


POSES = ["chai", "point", "shrug", "cheer"]
