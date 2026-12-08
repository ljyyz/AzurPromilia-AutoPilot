"""小型HUD离屏抗锯齿绘制；纯图片，不创建窗口或游戏输入。"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from skibo.hud_model import HUD_WIDTH, HUD_HEIGHT, BUTTON_RECT, MINIMAP_RECT, project_minimap, heading_chevron

SCALE = 3
FONT_SIZES = dict(small=12, body=13, title=14, metric=17)
# 右侧三行指标（计数/线路/剩余时间）共用同一图标槽位与文字起点：
# 图标占 178..190（中心 184），图标右缘到文字左缘固定 6px，图标垂直中线对齐文字行中线。
METRIC_ICON_LEFT, METRIC_ICON_RIGHT = 178, 190
METRIC_TEXT_LEFT = METRIC_ICON_RIGHT + 6


def _font(size, *, numeric=False):
    directory = Path('C:/Windows/Fonts')
    # 始终优先中文字体，避免 metric 字段含「点」「动作」等中文时出现框框字。
    names = ('msyhbd.ttc', 'msyh.ttc', 'simhei.ttf', 'seguisb.ttf')
    for name in names:
        path = directory / name
        if path.is_file():
            return ImageFont.truetype(str(path), size * SCALE)
    return ImageFont.load_default(size=size * SCALE)


_FONTS = {}


def render_hud(state):
    """3倍采样后缩回物理像素；外圆角使用真实alpha，不裁成硬Region。"""
    from skibo.patrol_hud import _token_rgb, _blend_rgb, _HUD_ALPHA
    colors = {name: _token_rgb(name, state.theme, state.palette) for name in (
        'background', 'foreground', 'card', 'muted_foreground', 'primary', 'warning', 'destructive')}
    colors['border'] = (_token_rgb('border', state.theme, state.palette) if state.theme == 'light'
                        else _blend_rgb((255, 255, 255), colors['background'], .13))
    image = Image.new('RGBA', (HUD_WIDTH * SCALE, HUD_HEIGHT * SCALE))
    draw = ImageDraw.Draw(image)

    def box(value):
        return tuple(round(v * SCALE) for v in value)

    def rounded(bounds, fill, radius=7, outline='border'):
        color = colors[fill] if isinstance(fill, str) else fill
        draw.rounded_rectangle(box(bounds), radius=radius * SCALE,
            fill=(*color, _HUD_ALPHA), outline=(*colors[outline], _HUD_ALPHA), width=SCALE)

    def text(value, bounds, *, color='foreground', font='body', centered=False):
        value = str(value)
        key = (font, font == 'metric')
        if key not in _FONTS:
            _FONTS[key] = _font(FONT_SIZES[font], numeric=font == 'metric')
        face = _FONTS[key]
        left, top, right, bottom = box(bounds)
        while value and draw.textlength(value, font=face) > right - left:
            value = value[:-2].rstrip('…') + '…' if len(value) > 2 else ''
        if not value:
            return
        extent = draw.textbbox((0, 0), value, font=face)
        x = left + ((right - left - draw.textlength(value, font=face)) / 2 if centered else 0)
        y = top + (bottom - top - (extent[3] - extent[1])) / 2 - extent[1]
        draw.text((round(x), round(y)), value, font=face, fill=(*colors[color], 255))

    def line(points, color='muted_foreground', width=1.3):
        draw.line([box(point) for point in points], fill=(*colors[color], 255),
                  width=max(1, round(width * SCALE)), joint='curve')

    def ellipse(bounds, color='muted_foreground', fill=False, width=1.2):
        draw.ellipse(box(bounds), fill=(*colors[color], 255) if fill else None,
                     outline=(*colors[color], 255), width=round(width * SCALE))

    rounded((.5, .5, HUD_WIDTH - .5, HUD_HEIGHT - .5), 'background', radius=12)
    text(state.route_title, (8, 6, 220, 29), font='title')
    if state.action:
        x, y, w, h = BUTTON_RECT
        action = 'destructive' if state.action != 'start' else 'primary'
        rounded((x, y, x+w, y+h), _blend_rgb(colors[action], colors['background'], .16))
        text(state.button_text, (x, y, x+w, y+h), color=action, font='small', centered=True)
    x, y, w, h = state.minimap_rect
    rounded((x, y, x+w, y+h), 'card')
    minimap = project_minimap(state, state.minimap_rect)
    for path in minimap.paths:
        if len(path) > 1:
            line(path, width=1.4)
        elif path:
            px, py = path[0]
            ellipse((px-1.5, py-1.5, px+1.5, py+1.5))
    # 巡航态航点只画小圆点：不编号、不插旗，当前点位同样是圆点。
    if not state.recording_id and not state.coordinates_only:
        for point in minimap.waypoints:
            if point is None:
                continue
            px, py = point
            ellipse((px-1.6, py-1.6, px+1.6, py+1.6), fill=True)
    if minimap.position is not None:
        px, py = minimap.position
        arrow = heading_chevron(minimap.position, state.heading)
        if arrow:
            line(arrow, 'warning', width=2.)
        else:
            ellipse((px-3.5, py-3.5, px+3.5, py+3.5), 'warning', fill=True)
    elif not minimap.paths:
        text('等待定位', (x, y, x+w, y+h), font='small', color='muted_foreground', centered=True)
    if state.coordinates_only:
        text('当前坐标', (180, 33, 274, 51), font='small', color='muted_foreground')
        if state.position is not None:
            text(f'X {state.position[0]:.1f}', (180, 53, 274, 75), font='body')
            text(f'Y {state.position[1]:.1f}', (180, 77, 274, 99), font='body')
        else:
            text(state.coordinate_text, (180, 56, 274, 82), font='body')
    if state.recording_id or state.coordinates_only:
        guide_color = 'primary' if state.guide in ('常驻坐标已同步', '常驻扫描中') else 'warning'
        text(state.guide, (8, 109, 274, 133), font='small', color=guide_color)
    if state.coordinates_only:
        return image.resize((HUD_WIDTH, HUD_HEIGHT), Image.Resampling.LANCZOS)
    status = ('warning' if state.info or state.paused or state.stop_only else
              'primary' if state.running else 'muted_foreground')
    ellipse((181, 39, 185, 43), status, fill=True)
    text(state.info or state.status, (190, 32, 274, 51), color=status, font='small')
    # 计数行图标：旗子插在点位上（旗杆 + 三角旗 + 底部圆点），整枚图标落在 178..190 槽位内。
    line([(180, 56), (180, 72)], width=1.2)
    draw.polygon([tuple(round(coordinate * SCALE) for coordinate in point)
                  for point in ((180, 56), (METRIC_ICON_RIGHT, 60), (180, 64))],
                 fill=(*colors['muted_foreground'], 255))
    ellipse((METRIC_ICON_LEFT, 70, 183, 75), fill=True)  # 底部圆点：旗杆立在这个点位上
    text(state.point_metric, (METRIC_TEXT_LEFT, 53, 274, 78), font='metric')
    # 线路图标：起点圆点 + 折线 + 终点圆点，两端圆点撑满同一槽位。
    line([(180, 94), (183, 87), (186, 93), (188, 87)], width=1.3)
    ellipse((METRIC_ICON_LEFT, 92, 182, 96), fill=True)
    ellipse((186, 85, METRIC_ICON_RIGHT, 89), fill=True)
    text(state.route_metric, (METRIC_TEXT_LEFT, 78, 274, 103), font='metric')
    if not state.recording_id:
        ellipse((METRIC_ICON_LEFT, 113, METRIC_ICON_RIGHT, 125))
        line([(184, 116), (184, 120), (187, 121)])
        # task_eta 是剩余时间粗估；「剩余约X分钟」较宽，用 small 字号并放宽右界避免省略号。
        text(state.task_eta, (METRIC_TEXT_LEFT, 105, 279, 133), font='small')
    return image.resize((HUD_WIDTH, HUD_HEIGHT), Image.Resampling.LANCZOS)
