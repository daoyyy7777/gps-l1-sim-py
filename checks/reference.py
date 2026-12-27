"""独立标量复核路径。无批量内插、无码表；偏近点角用不动点法，接收机转到发射坐标系。"""

import math as m

from gpsl1.rinex import MU, OMEGA, REL, WEEK, C


def evaluate(e, epoch, local, llh, rec, coeff):
    lat, lon, h = llh
    phi, lam = m.radians(lat), m.radians(lon)
    x, y, z = rec
    dt = 0.09
    for _ in range(7):
        t = epoch - e.toe_abs + (local - dt)
        semimajor = e.root * e.root
        mean = e.m0 + (m.sqrt(MU / semimajor**3) + e.dn) * t
        anomaly = mean
        for _ in range(12):
            anomaly = mean + e.e * m.sin(anomaly)
        true = 2 * m.atan2(
            m.sqrt(1 + e.e) * m.sin(anomaly / 2), m.sqrt(1 - e.e) * m.cos(anomaly / 2)
        )
        u = true + e.w
        a, b = m.sin(2 * u), m.cos(2 * u)
        r = semimajor * (1 - e.e * m.cos(anomaly)) + e.crc * b + e.crs * a
        inc = e.i0 + e.idot * t + e.cic * b + e.cis * a
        u += e.cuc * b + e.cus * a
        node = e.node + e.node_rate * t - OMEGA * (e.toe + t)
        sx = r * (m.cos(u) * m.cos(node) - m.sin(u) * m.sin(node) * m.cos(inc))
        sy = r * (m.cos(u) * m.sin(node) + m.sin(u) * m.cos(node) * m.cos(inc))
        sz = r * m.sin(u) * m.sin(inc)
        da = OMEGA * dt
        rx = x * m.cos(da) - y * m.sin(da)
        ry = y * m.cos(da) + x * m.sin(da)
        distance = m.dist((rx, ry, z), (sx, sy, sz))
        iono = trop = 0.0
        if coeff is not None:
            east = sy * m.cos(lam + da) - sx * m.sin(lam + da)
            north = (sz - z) * m.cos(phi) - (
                m.cos(lam + da) * (sx - rx) + m.sin(lam + da) * (sy - ry)
            ) * m.sin(phi)
            up = (sz - z) * m.sin(phi) + (
                m.cos(lam + da) * (sx - rx) + m.sin(lam + da) * (sy - ry)
            ) * m.cos(phi)
            az = m.atan2(east, north)
            el = max(m.asin(up / distance), m.radians(3))
            E = el / m.pi
            psi = 0.0137 / (E + 0.11) - 0.022
            pp = max(-0.416, min(0.416, lat / 180 + psi * m.cos(az)))
            ll = lon / 180 + psi * m.sin(az) / m.cos(pp * m.pi)
            geom = pp + 0.064 * m.cos((ll - 1.617) * m.pi)
            phase = ((epoch % WEEK + local + 43200 * ll) % 86400) - 50400
            period = max(72000, sum(coeff[4 + i] * geom**i for i in range(4)))
            amp = max(0, sum(coeff[i] * geom**i for i in range(4)))
            arg = 2 * m.pi * phase / period
            iono = (
                C
                * (1 + 16 * (0.53 - E) ** 3)
                * (5e-9 + amp * max(0, m.cos(arg)) if abs(arg) < m.pi / 2 else 5e-9)
            )
            trop = 2.42 * m.exp(-max(0, h) / 8000) / m.sin(el)
        dt = (distance + iono + trop) / C
    q = epoch - e.toc_abs + (local - dt)
    bias = e.af0 + e.af1 * q + e.af2 * q * q + REL * e.e * e.root * m.sin(anomaly)
    return distance + iono + trop - C * (bias - e.tgd), distance - iono + trop - C * bias
