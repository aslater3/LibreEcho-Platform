"""Offline, dimensionless DSP experiment. No PCM file, device or playback API.
Not measured protection limits, a vendor profile, or an Atmos/MPEG-H decoder.
"""
import math

RATE = 48000
DRIVERS = ('woofer', 'tweeter', 'right_mid', 'top_mid', 'left_mid')


class Section:
    def __init__(self, fc, high):
        x = math.tan(math.pi * fc / RATE)
        norm = 1 / (1 + math.sqrt(2) * x + x*x)
        self.b = norm if high else x*x*norm
        self.sign = -1 if high else 1
        self.a1 = 2*(x*x-1)*norm
        self.a2 = (1-math.sqrt(2)*x+x*x)*norm
        self.s1 = self.s2 = 0.0

    def step(self, x):
        y = self.b*x + self.s1
        self.s1 = 2*self.sign*self.b*x - self.a1*y + self.s2
        self.s2 = self.b*x - self.a2*y
        return y


class Simulator:
    """Five content buses -> five drivers. Illustrative crossover choices only."""
    def __init__(self, spatial=False, placement='free'):
        self.spatial = spatial
        self.bass = {'free': 1., 'wall': .75, 'corner': .55}[placement]
        self.latched = False
        bands = [(38, 180), (3200, None)] + [(180, 3200)]*3
        self.paths = [[Section(fc, high) for fc, high in ((lo, True), (hi, False))
                       if fc for _ in range(2)] for lo, hi in bands]

    def frame(self, content, *, healthy):
        if not healthy or len(content) != 5 or not all(math.isfinite(x) and abs(x) <= 1 for x in content):
            self.latched = True
        if self.latched:
            return (0.,)*5
        left, right, centre, lfe, top = content
        bass = lfe if self.spatial else sum(content)/5
        levels = [self.bass*bass, centre, .8*right+.2*centre,
                  .8*top+.2*centre, .8*left+.2*centre]
        result = []
        for x, chain in zip(levels, self.paths):
            for section in chain:
                x = section.step(x)
            result.append(.5*math.tanh(x))
        return tuple(result)

    def stereo(self, left, right, *, healthy):
        # Derive bass before spatial steering: stereo has no discrete LFE.
        mid, side = .5*(left+right), .5*(left-right)
        return self.frame((left, right, mid, mid, side if self.spatial else 0.),
                          healthy=healthy)


def measure(channel, hz, placement='free'):
    model = Simulator(True, placement)
    energy = [0.]*5
    for frame in range(RATE//4):
        x = [0.]*5
        x[channel] = .1*math.sin(2*math.pi*frame*hz/RATE)
        row = model.frame(x, healthy=True)
        if frame >= RATE//8:
            for i, y in enumerate(row):
                energy[i] += y*y
    return [math.sqrt(x/(RATE//8)) for x in energy]


if __name__ == '__main__':
    bass = measure(3, 80)
    assert bass[0] > measure(3, 80, 'wall')[0] > measure(3, 80, 'corner')[0] > 0
    assert bass[0] > 100*measure(3, 1500)[0] and not any(bass[1:])
    assert measure(2, 6500)[1] > 1000*measure(2, 100)[1]
    for content, driver in ((0, 4), (1, 2), (4, 3)):
        levels = measure(content, 800)
        assert levels[driver] > .01 and sum(x > 0 for x in levels) == 1
    for bad in [float('nan'), float('inf'), 2.]:
        model = Simulator(True)
        assert model.stereo(.25, .25, healthy=True)[0] > 0
        assert not any(model.stereo(bad, 0, healthy=True))
        assert not any(model.stereo(.25, .25, healthy=True))
    model = Simulator()
    assert not any(model.stereo(1, 1, healthy=False))
    assert not any(model.stereo(1, 1, healthy=True))
    print('PASS offline model: separation, placement, stereo bass, fault latch')
