/* Water and gravity for terrain.py: rivers cut the mountains, rain cuts the gullies, loose slopes slide.
   Grids are row-major floats, in metres. */
#include <stdlib.h>
#include <math.h>
#define API __declspec(dllexport)

static const int DX[8] = {1, 1, 0, -1, -1, -1, 0, 1}, DY[8] = {0, 1, 1, 1, 0, -1, -1, -1};
static const float DL[8] = {1, 1.41421356f, 1, 1.41421356f, 1, 1.41421356f, 1, 1.41421356f};

typedef struct { float z; int i; } Cell;
static Cell *heap; static int hn;
static void push(float z, int i) {
    int k = hn++;
    while (k) { int p = (k - 1) >> 1; if (heap[p].z <= z) break; heap[k] = heap[p]; k = p; }
    heap[k].z = z; heap[k].i = i;
}
static Cell pop(void) {
    Cell top = heap[0], last = heap[--hn]; int k = 0;
    for (;;) { int c = 2 * k + 1; if (c >= hn) break; if (c + 1 < hn && heap[c + 1].z < heap[c].z) c++; if (last.z <= heap[c].z) break; heap[k] = heap[c]; k = c; }
    heap[k] = last; return top;
}

/* Floods the land from the sea upward. order lists cells from the sea up; down is where each one drains. */
static int flood(const float *h, int n, float sea, int *order, int *down, float *full) {
    int N = n * n, m = 0; hn = 0;
    for (int i = 0; i < N; i++) down[i] = -2;
    for (int i = 0; i < N; i++) {
        int x = i % n, y = i / n;
        if (h[i] <= sea || !x || !y || x == n - 1 || y == n - 1) { down[i] = -1; full[i] = h[i]; push(h[i], i); }
    }
    while (hn) {
        Cell c = pop(); order[m++] = c.i; int x = c.i % n, y = c.i / n;
        for (int k = 0; k < 8; k++) {
            int a = x + DX[k], b = y + DY[k]; if (a < 0 || b < 0 || a >= n || b >= n) continue;
            int j = b * n + a; if (down[j] != -2) continue;
            down[j] = c.i; full[j] = h[j] > c.z ? h[j] : c.z + 1e-4f; push(full[j], j);
        }
    }
    /* On open slopes take the steepest way instead */
    for (int q = 0; q < m; q++) {
        int i = order[q]; if (down[i] < 0) continue; int x = i % n, y = i / n; float best = 0;
        for (int k = 0; k < 8; k++) {
            int a = x + DX[k], b = y + DY[k]; if (a < 0 || b < 0 || a >= n || b >= n) continue;
            int j = b * n + a; float s = (full[i] - full[j]) / DL[k]; if (s > best) { best = s; down[i] = j; }
        }
    }
    return m;
}

API void rivers(float *h, const float *uplift, int n, float dx, float sea, float K, float m, float dt, int steps, float creep, float *area) {
    int N = n * n; heap = malloc(sizeof(Cell) * (N + 8));
    int *order = malloc(4 * N), *down = malloc(4 * N); float *full = malloc(4 * N), *t = malloc(4 * N);
    int cnt = 0;
    for (int s = 0; s <= steps; s++) {
        /* Rivers seldom change course, so look for their way every third step */
        if (s % 3 == 0 || s == steps) cnt = flood(h, n, sea, order, down, full);
        for (int i = 0; i < N; i++) area[i] = dx * dx;
        for (int q = cnt - 1; q >= 0; q--) { int i = order[q]; if (down[i] >= 0) area[down[i]] += area[i]; }
        if (s == steps) break;
        for (int q = 0; q < cnt; q++) {
            int i = order[q], j = down[i]; if (j < 0) continue;
            float d = (abs(i - j) == 1 || abs(i - j) == n) ? dx : dx * 1.41421356f;
            float f = K * powf(area[i], m) * dt / d, up = h[i] + uplift[i] * dt, base = h[j] > sea ? h[j] : sea;
            float v = (up + f * base) / (1 + f); h[i] = v < up ? v : up;
        }
        if (creep > 0) {
            for (int i = 0; i < N; i++) t[i] = h[i];
            for (int y = 1; y < n - 1; y++) for (int x = 1; x < n - 1; x++) { int i = y * n + x; if (t[i] > sea) h[i] += creep * (t[i - 1] + t[i + 1] + t[i - n] + t[i + n] - 4 * t[i]); }
        }
    }
    free(heap); free(order); free(down); free(full); free(t);
}

/* Slopes steeper than `talus` (per cell, may vary) slide */
API void slide(float *h, const float *talus, int n, int steps) {
    int N = n * n; float *d = malloc(4 * N);
    for (int s = 0; s < steps; s++) {
        for (int i = 0; i < N; i++) d[i] = 0;
        for (int y = 1; y < n - 1; y++) for (int x = 1; x < n - 1; x++) {
            int i = y * n + x, w = -1; float best = 0;
            for (int k = 0; k < 8; k++) { int j = i + DY[k] * n + DX[k]; float e = h[i] - h[j] - talus[i] * DL[k]; if (e > best) { best = e; w = j; } }
            if (w >= 0) { d[i] -= best * 0.3f; d[w] += best * 0.3f; }
        }
        for (int i = 0; i < N; i++) h[i] += d[i];
    }
    free(d);
}

static __declspec(thread) unsigned long long R;
static float rnd(void) { R ^= R << 13; R ^= R >> 7; R ^= R << 17; return (float)((R >> 40) / 16777216.0); }

/* Raindrops that pick up soil on steep ground and leave it where they slow down. `hard` 0..1 resists.
   They fall on rows y0 to y1 only and travel at most `life` cells, so distant strips can run side by side. */
API void rain(float *h, const float *hard, float *wear, int n, int y0, int y1, float dx, float sea, long long drops, int life, float strength, unsigned long long seed) {
    R = seed * 88172645463325252ULL + 1;
    for (long long q = 0; q < drops; q++) {
        float x = 2 + rnd() * (n - 5), y = y0 + 2 + rnd() * (y1 - y0 - 5), vx = 0, vy = 0, speed = 1, water = 1, load = 0;
        for (int s = 0; s < life; s++) {
            int ix = (int)x, iy = (int)y; float u = x - ix, v = y - iy; int i = iy * n + ix;
            float a = h[i], b = h[i + 1], c = h[i + n], d = h[i + n + 1];
            float z = a * (1 - u) * (1 - v) + b * u * (1 - v) + c * (1 - u) * v + d * u * v;
            if (z < sea) break;
            float gx = ((b - a) * (1 - v) + (d - c) * v) / dx, gy = ((c - a) * (1 - u) + (d - b) * u) / dx;
            vx = vx * 0.35f - gx * 0.65f; vy = vy * 0.35f - gy * 0.65f;
            float l = sqrtf(vx * vx + vy * vy); if (l < 1e-5f) break; vx /= l; vy /= l;
            float nx = x + vx, ny = y + vy; if (nx < 2 || ny < 2 || nx > n - 4 || ny > n - 4) break;
            int jx = (int)nx, jy = (int)ny; float p = nx - jx, r = ny - jy; int j = jy * n + jx;
            float z2 = h[j] * (1 - p) * (1 - r) + h[j + 1] * p * (1 - r) + h[j + n] * (1 - p) * r + h[j + n + 1] * p * r;
            float fall = z - z2, hold = (fall > 0.004f * dx ? fall : 0.004f * dx) * speed * water * 1.6f;
            float w[4] = {(1 - u) * (1 - v), u * (1 - v), (1 - u) * v, u * v}; int id[4] = {i, i + 1, i + n, i + n + 1};
            if (fall < 0 || load > hold) {
                float put = fall < 0 ? (load < -fall ? load : -fall) : (load - hold) * 0.12f; load -= put;
                for (int k = 0; k < 4; k++) { h[id[k]] += put * w[k]; wear[id[k]] -= put * w[k]; }
            } else {
                float take = (hold - load) * 0.10f * strength * (1 - hard[i]); if (take > fall * 0.6f) take = fall * 0.6f; load += take;
                /* A soft brush, so the cuts are not one cell wide */
                static const float B[3] = {0.25f, 0.5f, 0.25f};
                int cx = u > 0.5f ? ix + 1 : ix, cy = v > 0.5f ? iy + 1 : iy;
                for (int e = -1; e <= 1; e++) for (int f = -1; f <= 1; f++) { int k = (cy + e) * n + cx + f; h[k] -= take * B[e + 1] * B[f + 1]; wear[k] += take * B[e + 1] * B[f + 1]; }
            }
            speed = sqrtf(speed * speed * 0.9f + (fall > 0 ? fall / dx * 2.0f : 0)); if (speed > 4) speed = 4;
            water *= 0.985f; x = nx; y = ny;
        }
    }
}

/* How much of the sky each cell sees, looking `reach` cells out along 12 lines */
API void sky(const float *h, float *out, int n, float dx, int reach) {
    for (int y = 0; y < n; y++) for (int x = 0; x < n; x++) {
        float sum = 0;
        for (int a = 0; a < 12; a++) {
            float c = cosf(a * 0.5235988f), s = sinf(a * 0.5235988f), top = 0;
            for (int k = 1; k <= reach; k = k * 3 / 2 + 1) {
                int i = (int)(x + c * k + 0.5f), j = (int)(y + s * k + 0.5f); if (i < 0 || j < 0 || i >= n || j >= n) break;
                float t = (h[j * n + i] - h[y * n + x]) / (k * dx); if (t > top) top = t;
            }
            sum += 1 / sqrtf(1 + top * top);
        }
        out[y * n + x] = sum / 12;
    }
}

/* Smooth noise: random values g on a 256 by 256 lattice, blended between. Adds amp times it (or its ridges) to out. */
API void waves(const float *x, const float *y, float *out, long long count, const float *g, float size, float c, float s, float ox, float oy, float amp, int ridge) {
    for (long long k = 0; k < count; k++) {
        float u = (x[k] * c - y[k] * s) / size + ox, v = (x[k] * s + y[k] * c) / size + oy, fu = floorf(u), fv = floorf(v);
        int i = (int)fu, j = (int)fv; u -= fu; v -= fv;
        u = u * u * u * (u * (u * 6 - 15) + 10); v = v * v * v * (v * (v * 6 - 15) + 10);
        const float *p = g + (j & 255) * 256, *q = g + ((j + 1) & 255) * 256;
        float a = p[i & 255] * (1 - u) + p[(i + 1) & 255] * u, b = q[i & 255] * (1 - u) + q[(i + 1) & 255] * u, w = a * (1 - v) + b * v;
        out[k] += amp * (ridge ? 1 - 2 * fabsf(w) : w);
    }
}

/* ---- Cliffs. A height for each place cannot show ledges and cracks in an upright wall, so the walls
   are cut from solid rock: f is how far a point stands outside the stone, and the skin where f = 0 is meshed. */
static unsigned hash3(int x, int y, int z) { unsigned h = (unsigned)x * 374761393u + (unsigned)y * 668265263u + (unsigned)z * 2147483647u + 974711u; h = (h ^ (h >> 13)) * 1274126177u; h ^= h >> 16; return h * 2654435761u; }
static float lump(float x, float y, float z) {
    float fx = floorf(x), fy = floorf(y), fz = floorf(z); int i = (int)fx, j = (int)fy, k = (int)fz; float u = x - fx, v = y - fy, w = z - fz, s = 0;
    u = u * u * (3 - 2 * u); v = v * v * (3 - 2 * v); w = w * w * (3 - 2 * w);
    for (int c = 0; c < 8; c++) s += (hash3(i + (c & 1), j + ((c >> 1) & 1), k + (c >> 2)) >> 8) / 16777216.0f * ((c & 1) ? u : 1 - u) * ((c & 2) ? v : 1 - v) * ((c & 4) ? w : 1 - w);
    return s * 2 - 1;
}
static float ridge3(float x, float y, float z) { return 1 - 2 * fabsf(lump(x, y, z)); }
static float at2(const float *a, int n, float u, float v) {
    if (u < 0) u = 0; if (v < 0) v = 0; if (u > n - 1.001f) u = n - 1.001f; if (v > n - 1.001f) v = n - 1.001f;
    int i = (int)u, j = (int)v; float p = u - i, q = v - j; const float *b = a + (long long)j * n + i;
    return (b[0] * (1 - p) + b[1] * p) * (1 - q) + (b[n] * (1 - p) + b[n + 1] * p) * q;
}
/* Granite: long upright corners and cracks, a few ledges, flakes that have fallen away */
static float granite(float x, float y, float z) {
    float bx = x + 9 * lump(x / 60, y / 60, z / 130), by = y + 9 * lump(x / 60 + 7, y / 60, z / 130);
    float a = 4.6f * ridge3(bx / 46, by / 46, z / 420);
    a += 1.9f * ridge3(bx / 13, by / 13, z / 120 + 5);
    float led = lump(x / 150, y / 150, z / 26 + 0.4f * lump(x / 40, y / 40, z / 40)); a += 2.6f * (led > 0 ? led : led * 0.3f);
    float fl = lump(x / 24 + 3, y / 24, z / 48); a += fl > 0.18f ? 1.5f : fl < -0.3f ? -1.2f : 0;
    a += 0.75f * lump(x / 5.2f, y / 5.2f, z / 7.5f) + 0.38f * lump(x / 2.4f, y / 2.4f, z / 2.9f);
    return a;
}
/* One block of cells of size s with its corner at (x0, y0, z0). Returns counts; call with enough room. */
API int cliff(const float *h, const float *top, const float *bottom, const float *lean, const float *amp, const float *keep, int n, float d, float x0, float y0, float z0, float s, int nx, int ny, int nz, float *P, float *N, unsigned *T, int maxp, int maxt, int *ntri) {
    int mx = nx + 3, my = ny + 3, mz = nz + 3; long long M = (long long)mx * my * mz;
    float *f = malloc(4 * M); int *id = malloc(4 * M); int np = 0, nt = 0;
    #define AT(i, j, k) (((long long)(k) * my + (j)) * mx + (i))
    for (int j = 0; j < my; j++) for (int i = 0; i < mx; i++) {
        float x = x0 + (i - 1) * s, y = y0 + (j - 1) * s, u = x / d + n * 0.5f - 0.5f, v = y / d + n * 0.5f - 0.5f;
        float g = at2(h, n, u, v), c = at2(lean, n, u, v), a = at2(amp, n, u, v), hi = at2(top, n, u, v) + 0.5f * lump(x / 7, y / 7, 1), lo = at2(bottom, n, u, v);
        for (int k = 0; k < mz; k++) {
            float z = z0 + (k - 1) * s, e = (z - g) * c;
            /* The rock may bulge and crack sideways, but never rise above the rim or sink below the foot nearby */
            if (a > 0.004f && e > -14 && e < 14) { e -= a * granite(x, y, z); if (z - hi > e) e = z - hi; if (z - lo < e) e = z - lo; }
            f[AT(i, j, k)] = e;
        }
    }
    for (long long q = 0; q < M; q++) id[q] = -1;
    for (int k = 0; k < mz - 1; k++) for (int j = 0; j < my - 1; j++) for (int i = 0; i < mx - 1; i++) {
        float c[8]; int in = 0; for (int q = 0; q < 8; q++) { c[q] = f[AT(i + (q & 1), j + ((q >> 1) & 1), k + (q >> 2))]; in += c[q] < 0; }
        if (!in || in == 8) continue;
        float X = 0, Y = 0, Z = 0; int m = 0;
        static const int E[12][2] = {{0, 1}, {2, 3}, {4, 5}, {6, 7}, {0, 2}, {1, 3}, {4, 6}, {5, 7}, {0, 4}, {1, 5}, {2, 6}, {3, 7}};
        for (int e = 0; e < 12; e++) { int a = E[e][0], b = E[e][1]; if ((c[a] < 0) == (c[b] < 0)) continue; float t = c[a] / (c[a] - c[b]);
            X += (a & 1) + t * ((b & 1) - (a & 1)); Y += ((a >> 1) & 1) + t * (((b >> 1) & 1) - ((a >> 1) & 1)); Z += (a >> 2) + t * ((b >> 2) - (a >> 2)); m++; }
        if (np >= maxp) goto out;
        X /= m; Y /= m; Z /= m;
        P[np * 3] = x0 + (i - 1 + X) * s; P[np * 3 + 1] = y0 + (j - 1 + Y) * s; P[np * 3 + 2] = z0 + (k - 1 + Z) * s;
        float gx = (c[1] - c[0]) * (1 - Y) * (1 - Z) + (c[3] - c[2]) * Y * (1 - Z) + (c[5] - c[4]) * (1 - Y) * Z + (c[7] - c[6]) * Y * Z;
        float gy = (c[2] - c[0]) * (1 - X) * (1 - Z) + (c[3] - c[1]) * X * (1 - Z) + (c[6] - c[4]) * (1 - X) * Z + (c[7] - c[5]) * X * Z;
        float gz = (c[4] - c[0]) * (1 - X) * (1 - Y) + (c[5] - c[1]) * X * (1 - Y) + (c[6] - c[2]) * (1 - X) * Y + (c[7] - c[3]) * X * Y;
        float l = sqrtf(gx * gx + gy * gy + gz * gz) + 1e-9f; N[np * 3] = gx / l; N[np * 3 + 1] = gy / l; N[np * 3 + 2] = gz / l;
        id[AT(i, j, k)] = np++;
    }
    /* A face across every edge that passes through the skin; each block owns the edges that start inside it */
    for (int k = 1; k <= nz; k++) for (int j = 1; j <= ny; j++) for (int i = 1; i <= nx; i++) {
        float a = f[AT(i, j, k)]; float w = at2(keep, n, (x0 + (i - 1) * s) / d + n * 0.5f - 0.5f, (y0 + (j - 1) * s) / d + n * 0.5f - 0.5f); if (w < 0.5f) continue;
        for (int ax = 0; ax < 3; ax++) {
            float b = f[AT(i + (ax == 0), j + (ax == 1), k + (ax == 2))]; if ((a < 0) == (b < 0)) continue;
            int q[4];
            if (ax == 0) { q[0] = id[AT(i, j - 1, k - 1)]; q[1] = id[AT(i, j, k - 1)]; q[2] = id[AT(i, j, k)]; q[3] = id[AT(i, j - 1, k)]; }
            else if (ax == 1) { q[0] = id[AT(i - 1, j, k - 1)]; q[1] = id[AT(i - 1, j, k)]; q[2] = id[AT(i, j, k)]; q[3] = id[AT(i, j, k - 1)]; }
            else { q[0] = id[AT(i - 1, j - 1, k)]; q[1] = id[AT(i, j - 1, k)]; q[2] = id[AT(i, j, k)]; q[3] = id[AT(i - 1, j, k)]; }
            if (q[0] < 0 || q[1] < 0 || q[2] < 0 || q[3] < 0 || nt + 2 > maxt) continue;
            int fl = a < 0; unsigned *t = T + nt * 3;
            t[0] = q[0]; t[1] = q[fl ? 1 : 2]; t[2] = q[fl ? 2 : 1]; t[3] = q[0]; t[4] = q[fl ? 2 : 3]; t[5] = q[fl ? 3 : 2]; nt += 2;
        }
    }
out:
    free(f); free(id); *ntri = nt; return np;
}
