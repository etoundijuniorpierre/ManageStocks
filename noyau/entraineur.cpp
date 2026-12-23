// Entraînement du réseau de lecture, sans bibliothèque externe.
//   entraineur lecteur exemples.txt sortie.bin passes bits dim cache [validation.txt]
// exemples.txt : une ligne par nom, morceaux "étiquette + texte" séparés par une tabulation.
#include <algorithm>
#include <chrono>
#include <fstream>
#include <iostream>
#include <numeric>
#include <random>
#include <thread>
#include "reseau.hpp"
using namespace tv;
using Horloge = std::chrono::steady_clock;

static int fils() { int n = (int)std::thread::hardware_concurrency() / 2; return n < 1 ? 1 : n; }

struct Exemple { std::vector<std::vector<uint32_t>> ix; std::vector<uint8_t> y; };

static bool lire_ligne(const std::string& l, u32str& s, std::vector<uint8_t>& ec) {
    s.clear(); ec.clear();
    size_t i = 0;
    while (i < l.size()) {
        size_t j = l.find('\t', i); if (j == std::string::npos) j = l.size();
        const char* p = strchr(ETIQ, l[i]); if (!p || !*p) return false;
        u32str m = depuis_utf8(l.data() + i + 1, j - i - 1);
        s += m; ec.insert(ec.end(), m.size(), (uint8_t)(p - ETIQ));
        i = j + 1;
    }
    return !s.empty();
}

struct Adam {
    std::vector<float> m, v; float lr; long t = 0;
    void init(size_t n) { m.assign(n, 0); v.assign(n, 0); }
    void pas(std::vector<float>& w, const std::vector<float>& g, float lr) {
        t++; float a = lr * std::sqrt(1 - std::pow(0.999f, (float)t)) / (1 - std::pow(0.9f, (float)t));
        for (size_t i = 0; i < w.size(); i++) {
            m[i] = 0.9f * m[i] + 0.1f * g[i]; v[i] = 0.999f * v[i] + 0.001f * g[i] * g[i];
            w[i] -= a * m[i] / (std::sqrt(v[i]) + 1e-8f);
        }
    }
};

struct Tampon {  // gradients d'un fil
    std::vector<float> E, A, W[COUCHES], S; std::vector<uint32_t> touche; std::vector<uint8_t> vu;
    double perte = 0; long n = 0, ok = 0;
    std::vector<float> x[COUCHES + 1], dx, dy, e; std::vector<std::vector<uint32_t>> ix;
};

static void passe(const Lecteur& m, const Exemple& ex, Tampon& g, std::mt19937& al, bool apprendre) {
    int C = m.f.cache, D = m.f.dim; size_t n = ex.y.size();
    auto& ix = g.ix; ix = ex.ix;
    if (apprendre) for (auto& v : ix) if (v.size() > 3 && al() % 100 < 12) v.erase(v.begin());  // oubli du mot exact
    g.e.assign(n * D, 0.f);
    for (auto& x : g.x) x.assign(n * C, 0.f);
    for (size_t t = 0; t < n; t++) {
        float* e = &g.e[t * D];
        for (uint32_t i : ix[t]) { const float* p = &m.E[(size_t)i * D]; for (int d = 0; d < D; d++) e[d] += p[d]; }
        for (int c = 0; c < C; c++) {
            const float* a = &m.A[(size_t)c * (D + 1)]; float v = a[D];
            for (int d = 0; d < D; d++) v += a[d] * e[d];
            g.x[0][t * C + c] = v;
        }
    }
    int K = 3 * C + 1;
    for (int l = 0; l < COUCHES; l++) {
        int s = DILAT[l]; auto& x = g.x[l]; auto& y = g.x[l + 1];
        for (size_t t = 0; t < n; t++) for (int c = 0; c < C; c++) {
            const float* w = &m.W[l][(size_t)c * K]; float v = w[3 * C];
            if ((int)t >= s) { const float* q = &x[(t - s) * C]; for (int d = 0; d < C; d++) v += w[d] * q[d]; }
            { const float* q = &x[t * C]; for (int d = 0; d < C; d++) v += w[C + d] * q[d]; }
            if (t + s < n) { const float* q = &x[(t + s) * C]; for (int d = 0; d < C; d++) v += w[2 * C + d] * q[d]; }
            y[t * C + c] = x[t * C + c] + (v > 0 ? v : 0);
        }
    }
    g.dy.assign(n * C, 0.f);
    auto& h = g.x[COUCHES];
    for (size_t t = 0; t < n; t++) {
        float z[NB_ETIQ], mx = -1e9f, som = 0; int b = 0;
        for (int k = 0; k < NB_ETIQ; k++) {
            const float* w = &m.S[(size_t)k * (C + 1)]; float v = w[C];
            for (int d = 0; d < C; d++) v += w[d] * h[t * C + d];
            z[k] = v; if (v > mx) { mx = v; b = k; }
        }
        for (float& v : z) som += (v = std::exp(v - mx));
        int y = ex.y[t]; g.perte -= std::log(z[y] / som + 1e-9); g.n++; g.ok += b == y;
        if (!apprendre) continue;
        for (int k = 0; k < NB_ETIQ; k++) {
            float d1 = z[k] / som - (k == y);
            const float* w = &m.S[(size_t)k * (C + 1)]; float* gs = &g.S[(size_t)k * (C + 1)];
            for (int d = 0; d < C; d++) { gs[d] += d1 * h[t * C + d]; g.dy[t * C + d] += d1 * w[d]; }
            gs[C] += d1;
        }
    }
    if (!apprendre) return;
    for (int l = COUCHES - 1; l >= 0; l--) {
        int s = DILAT[l]; auto& x = g.x[l]; auto& y = g.x[l + 1];
        g.dx = g.dy;
        for (size_t t = 0; t < n; t++) for (int c = 0; c < C; c++) {
            if (y[t * C + c] <= x[t * C + c]) continue;   // ReLU inactif
            float d1 = g.dy[t * C + c]; if (d1 == 0) continue;
            const float* w = &m.W[l][(size_t)c * K]; float* gw = &g.W[l][(size_t)c * K];
            if ((int)t >= s) { const float* q = &x[(t - s) * C]; float* r = &g.dx[(t - s) * C]; for (int d = 0; d < C; d++) { gw[d] += d1 * q[d]; r[d] += d1 * w[d]; } }
            { const float* q = &x[t * C]; float* r = &g.dx[t * C]; for (int d = 0; d < C; d++) { gw[C + d] += d1 * q[d]; r[d] += d1 * w[C + d]; } }
            if (t + s < n) { const float* q = &x[(t + s) * C]; float* r = &g.dx[(t + s) * C]; for (int d = 0; d < C; d++) { gw[2 * C + d] += d1 * q[d]; r[d] += d1 * w[2 * C + d]; } }
            gw[3 * C] += d1;
        }
        std::swap(g.dx, g.dy);
    }
    std::vector<float> de(D);
    for (size_t t = 0; t < n; t++) {
        std::fill(de.begin(), de.end(), 0.f);
        for (int c = 0; c < C; c++) {
            float d1 = g.dy[t * C + c]; const float* a = &m.A[(size_t)c * (D + 1)]; float* ga = &g.A[(size_t)c * (D + 1)];
            for (int d = 0; d < D; d++) { ga[d] += d1 * g.e[t * D + d]; de[d] += d1 * a[d]; }
            ga[D] += d1;
        }
        for (uint32_t i : ix[t]) {
            if (!g.vu[i]) { g.vu[i] = 1; g.touche.push_back(i); }
            float* p = &g.E[(size_t)i * D]; for (int d = 0; d < D; d++) p[d] += de[d];
        }
    }
}

static std::vector<Exemple> charger_exemples(const char* f, uint32_t masque) {
    std::ifstream in(f, std::ios::binary); std::vector<std::string> ls; std::string l;
    while (std::getline(in, l)) { if (!l.empty() && l.back() == '\r') l.pop_back(); if (!l.empty()) ls.push_back(l); }
    std::vector<Exemple> r(ls.size()); std::vector<std::thread> th; int F = fils();
    for (int k = 0; k < F; k++) th.emplace_back([&, k] {
        u32str s; std::vector<uint8_t> ec;
        for (size_t i = k; i < ls.size(); i += F) {
            if (!lire_ligne(ls[i], s, ec)) continue;
            auto js = decouper(s); indices(s, js, masque, r[i].ix);
            for (auto& j : js) r[i].y.push_back(ec[j.debut]);
        }
    });
    for (auto& t : th) t.join();
    return r;
}

static int apprendre_lecteur(int c, char** v) {
    int passes = atoi(v[4]); Lecteur m; m.allouer({atoi(v[5]), atoi(v[6]), atoi(v[7])});
    std::mt19937 al(7); std::normal_distribution<float> nd(0, 1);
    for (auto& x : m.E) x = nd(al) * 0.05f;
    for (auto& x : m.A) x = nd(al) / std::sqrt((float)m.f.dim);
    for (auto& w : m.W) for (auto& x : w) x = nd(al) * 0.5f / std::sqrt(3.f * m.f.cache);
    for (auto& x : m.S) x = nd(al) * 0.05f;
    uint32_t masque = (1u << m.f.bits) - 1;
    auto ex = charger_exemples(v[2], masque); std::vector<Exemple> val; if (c > 8) val = charger_exemples(v[8], masque);
    std::cout << ex.size() << " exemples, " << val.size() << " de validation" << std::endl;
    int F = fils(); std::vector<Tampon> g(F);
    for (auto& t : g) { t.E.assign(m.E.size(), 0); t.A.assign(m.A.size(), 0); for (int l = 0; l < COUCHES; l++) t.W[l].assign(m.W[l].size(), 0); t.S.assign(m.S.size(), 0); t.vu.assign(masque + 1, 0); }
    Adam oA, oW[COUCHES], oS; oA.init(m.A.size()); oS.init(m.S.size()); for (int l = 0; l < COUCHES; l++) oW[l].init(m.W[l].size());
    std::vector<float> vE(m.E.size(), 0);
    std::vector<size_t> ordre(ex.size()); std::iota(ordre.begin(), ordre.end(), 0);
    const size_t L = 96; long pas = 0, total = passes * (long)(ex.size() / L + 1);
    std::vector<std::mt19937> als; for (int k = 0; k < F; k++) als.emplace_back(100 + k);
    auto t0 = Horloge::now();
    for (int p = 0; p < passes; p++) {
        std::shuffle(ordre.begin(), ordre.end(), al);
        for (auto& t : g) t.perte = 0, t.n = 0, t.ok = 0;
        for (size_t i0 = 0; i0 < ordre.size(); i0 += L, pas++) {
            size_t i1 = std::min(ordre.size(), i0 + L); std::vector<std::thread> th;
            for (int k = 0; k < F; k++) th.emplace_back([&, k] { for (size_t i = i0 + k; i < i1; i += F) if (!ex[ordre[i]].y.empty()) passe(m, ex[ordre[i]], g[k], als[k], true); });
            for (auto& t : th) t.join();
            float pr = (float)pas / total, lr = 0.003f * std::min(1.f, pas / 200.f) * (1.f - pr) + 1e-5f, ech = 1.f / ((i1 - i0) * 20.f);
            auto fusion = [&](auto prendre, std::vector<float>& w, Adam& o) {
                auto& a = prendre(g[0]);
                for (int k = 1; k < F; k++) { auto& b = prendre(g[k]); for (size_t j = 0; j < a.size(); j++) { a[j] += b[j]; b[j] = 0; } }
                for (auto& x : a) x *= ech;
                o.pas(w, a, lr); std::fill(a.begin(), a.end(), 0.f);
            };
            fusion([](Tampon& t) -> std::vector<float>& { return t.A; }, m.A, oA);
            for (int l = 0; l < COUCHES; l++) fusion([l](Tampon& t) -> std::vector<float>& { return t.W[l]; }, m.W[l], oW[l]);
            fusion([](Tampon& t) -> std::vector<float>& { return t.S; }, m.S, oS);
            int D = m.f.dim;
            for (int k = 0; k < F; k++) {                       // plongement : RMSprop clairsemé
                for (uint32_t i : g[k].touche) {
                    float* a = &g[k].E[(size_t)i * D];
                    for (int k2 = k + 1; k2 < F; k2++) if (g[k2].vu[i]) { float* b = &g[k2].E[(size_t)i * D]; for (int d = 0; d < D; d++) { a[d] += b[d]; b[d] = 0; } }
                    bool nul = true; for (int d = 0; d < D; d++) nul &= a[d] == 0; if (nul) continue;
                    for (int d = 0; d < D; d++) {
                        size_t q = (size_t)i * D + d; float x = a[d] * ech; a[d] = 0;
                        vE[q] = 0.99f * vE[q] + 0.01f * x * x; m.E[q] -= lr * 0.5f * x / (std::sqrt(vE[q]) + 1e-6f);
                    }
                }
            }
            for (auto& t : g) { for (uint32_t i : t.touche) t.vu[i] = 0; t.touche.clear(); }
        }
        double pe = 0; long n = 0, ok = 0; for (auto& t : g) pe += t.perte, n += t.n, ok += t.ok;
        Tampon e; e.vu.assign(masque + 1, 0); for (auto& x : val) if (!x.y.empty()) passe(m, x, e, al, false);
        std::cout << "passe " << p + 1 << " perte " << pe / n << " justes " << 100.0 * ok / n;
        if (e.n) std::cout << " | validation " << e.perte / e.n << " " << 100.0 * e.ok / e.n;
        std::cout << " | " << std::chrono::duration<double>(Horloge::now() - t0).count() << " s" << std::endl;
        FILE* fp = fopen(v[3], "wb"); sauver(m, fp); fclose(fp);
    }
    return 0;
}

int main(int c, char** v) {
    if (c >= 8 && !strcmp(v[1], "lecteur")) return apprendre_lecteur(c, v);
    std::cerr << "usage : voir l'en-tete du fichier\n"; return 2;
}
