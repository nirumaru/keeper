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
