"""Monitor-relative placement in Qt logical pixels, including negative origins."""


def clamp(rect, area):
    x, y, w, h = rect
    ax, ay, aw, ah = area
    w, h = min(w, aw), min(h, ah)
    return (max(ax, min(x, ax+aw-w)), max(ay, min(y, ay+ah-h)), w, h)


def remember(rect, area):
    x, y, w, h = rect
    ax, ay, aw, ah = area
    right = x+w/2 > ax+aw/2
    bottom = y+h/2 > ay+ah/2
    return {'anchor': ('bottom' if bottom else 'top') + '-' + ('right' if right else 'left'),
            'offset_x': max(0, ax+aw-x-w if right else x-ax),
            'offset_y': max(0, ay+ah-y-h if bottom else y-ay)}


def restore(saved, area):
    ax, ay, aw, ah = area
    w, h = saved['w'], saved['h']
    anchor = saved.get('anchor', 'top-left')
    dx, dy = saved.get('offset_x', 40), saved.get('offset_y', 40)
    x = ax+aw-w-dx if anchor.endswith('right') else ax+dx
    y = ay+ah-h-dy if anchor.startswith('bottom') else ay+dy
    return clamp((x, y, w, h), area)
