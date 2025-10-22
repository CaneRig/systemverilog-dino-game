import json

class svimg:
    width: int
    height: int
    color_count: int
    pixels: list[list[int]]

    def __init__(self, width: int, height: int, color_count: int, pixels: list[list[int]]):
        self.width = width
        self.height = height
        self.color_count = color_count
        self.pixels = pixels

    def transparent() -> int:
        return 0
    
_WIDTH_KEY = 'width'
_HEIGHT_KEY = 'height'
_COLOR_COUNT_KEY = 'color_count'
_PIXELS_KEY = 'pixels'



def load_svimg(text: str) -> svimg:
    kw = json.loads(text)

    width = kw[_WIDTH_KEY]
    height = kw[_HEIGHT_KEY]
    color_count = kw[_COLOR_COUNT_KEY]
    
    def resize(ls: list[int]):
        if ls != width:
            ls = ls[:width]
            ls = ls + [0]*(width - len(ls))
        return ls
    pixels = kw[_PIXELS_KEY]
    pixels = list(map(resize, pixels))
    if len(pixels) != height:
        pixels = pixels[:height]
        pixels = pixels + [[0]*width for i in range(height - len(pixels))]

    return svimg(width, height, color_count, pixels)

def save_svimg(img: svimg) -> str:
    kw = {
        _WIDTH_KEY: img.width,
        _HEIGHT_KEY: img.height,
        _COLOR_COUNT_KEY: img.color_count,
        _PIXELS_KEY: img.pixels,
    }

    return json.dumps(kw)