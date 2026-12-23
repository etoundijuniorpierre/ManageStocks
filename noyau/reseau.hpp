// Petit réseau de neurones : étiquette chaque jeton d'un nom de fichier.
//   plongement (somme d'indices hachés) -> convolutions dilatées résiduelles -> étiquettes
#pragma once
#include <cmath>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>
#include "texte.hpp"

namespace tv {

// O bruit, T titre, S saison, E épisode, N titre d'épisode, Y année, K genre (OVA, film...), P partie
constexpr int NB_ETIQ = 8;
constexpr const char* ETIQ = "OTSENYKP";
constexpr int COUCHES = 5;
constexpr int DILAT[COUCHES] = {1, 2, 4, 8, 16};

struct Forme { int bits, dim, cache; };

struct Lecteur {
    Forme f{};
    std::vector<float> E;                 // 2^bits x dim
    std::vector<float> A;                 // dim -> cache, + biais
    std::vector<float> W[COUCHES];        // 3*cache -> cache, + biais
    std::vector<float> S;                 // cache -> NB_ETIQ, + biais

    void allouer(Forme g) {
        f = g;
        E.assign((size_t)(1u << f.bits) * f.dim, 0.f);
        A.assign((size_t)f.cache * (f.dim + 1), 0.f);
        for (auto& w : W) w.assign((size_t)f.cache * (3 * f.cache + 1), 0.f);
        S.assign((size_t)NB_ETIQ * (f.cache + 1), 0.f);
    }
    std::vector<std::vector<float>*> blocs() {
        std::vector<std::vector<float>*> b{&E, &A};
        for (auto& w : W) b.push_back(&w);
        b.push_back(&S);
        return b;
    }

    // Probabilités [jeton][étiquette]
    void lire(const u32str& s, const std::vector<Jeton>& js, std::vector<float>& prob) const {
        std::vector<std::vector<uint32_t>> ix;
        indices(s, js, (1u << f.bits) - 1, ix);
        size_t n = js.size(); int C = f.cache, D = f.dim;
        std::vector<float> x(n * C), y(n * C), e(D);
        for (size_t t = 0; t < n; t++) {
            std::fill(e.begin(), e.end(), 0.f);
            for (uint32_t i : ix[t]) { const float* p = &E[(size_t)i * D]; for (int d = 0; d < D; d++) e[d] += p[d]; }
            for (int c = 0; c < C; c++) {
                const float* a = &A[(size_t)c * (D + 1)]; float v = a[D];
                for (int d = 0; d < D; d++) v += a[d] * e[d];
                x[t * C + c] = v;
            }
        }
        for (int l = 0; l < COUCHES; l++) {
            int g = DILAT[l];
            for (size_t t = 0; t < n; t++)
                for (int c = 0; c < C; c++) {
                    const float* w = &W[l][(size_t)c * (3 * C + 1)]; float v = w[3 * C];
                    if ((int)t - g >= 0) { const float* q = &x[(t - g) * C]; for (int d = 0; d < C; d++) v += w[d] * q[d]; }
                    { const float* q = &x[t * C]; for (int d = 0; d < C; d++) v += w[C + d] * q[d]; }
                    if (t + g < n) { const float* q = &x[(t + g) * C]; for (int d = 0; d < C; d++) v += w[2 * C + d] * q[d]; }
                    y[t * C + c] = x[t * C + c] + (v > 0 ? v : 0);
                }
            std::swap(x, y);
        }
        prob.assign(n * NB_ETIQ, 0.f);
        for (size_t t = 0; t < n; t++) {
            float z[NB_ETIQ], mx = -1e9f, som = 0;
            for (int k = 0; k < NB_ETIQ; k++) {
                const float* w = &S[(size_t)k * (C + 1)]; float v = w[C];
                for (int d = 0; d < C; d++) v += w[d] * x[t * C + d];
                z[k] = v; if (v > mx) mx = v;
            }
            for (int k = 0; k < NB_ETIQ; k++) som += (z[k] = std::exp(z[k] - mx));
            for (int k = 0; k < NB_ETIQ; k++) prob[t * NB_ETIQ + k] = z[k] / som;
        }
    }
};

// ---------- Fichier de poids : entiers 8 bits, une échelle par ligne ----------
inline void ecrire_q8(FILE* fp, const std::vector<float>& v, int ligne) {
    size_t n = v.size() / ligne;
    std::vector<int8_t> q(ligne);
    for (size_t i = 0; i < n; i++) {
        float m = 0; for (int j = 0; j < ligne; j++) m = std::max(m, std::fabs(v[i * ligne + j]));
        float e = m > 0 ? m / 127.f : 0.f;
        for (int j = 0; j < ligne; j++) q[j] = e > 0 ? (int8_t)std::lround(v[i * ligne + j] / e) : 0;
        fwrite(&e, 4, 1, fp); fwrite(q.data(), 1, ligne, fp);
    }
}
inline bool lire_q8(FILE* fp, std::vector<float>& v, int ligne) {
    size_t n = v.size() / ligne;
    std::vector<int8_t> q(ligne);
    for (size_t i = 0; i < n; i++) {
        float e;
        if (fread(&e, 4, 1, fp) != 1 || fread(q.data(), 1, ligne, fp) != (size_t)ligne) return false;
        for (int j = 0; j < ligne; j++) v[i * ligne + j] = q[j] * e;
    }
    return true;
}
inline bool sauver(Lecteur& m, FILE* fp) {
    int h[4] = {0x31564C54, m.f.bits, m.f.dim, m.f.cache};
    fwrite(h, 4, 4, fp);
    ecrire_q8(fp, m.E, m.f.dim); ecrire_q8(fp, m.A, m.f.dim + 1);
    for (auto& w : m.W) ecrire_q8(fp, w, 3 * m.f.cache + 1);
    ecrire_q8(fp, m.S, m.f.cache + 1);
    return true;
}
inline bool charger(Lecteur& m, FILE* fp) {
    int h[4];
    if (fread(h, 4, 4, fp) != 4 || h[0] != 0x31564C54) return false;
    if (h[1] < 4 || h[1] > 22 || h[2] < 1 || h[2] > 512 || h[3] < 1 || h[3] > 512) return false;
    m.allouer({h[1], h[2], h[3]});
    if (!lire_q8(fp, m.E, m.f.dim) || !lire_q8(fp, m.A, m.f.dim + 1)) return false;
    for (auto& w : m.W) if (!lire_q8(fp, w, 3 * m.f.cache + 1)) return false;
    return lire_q8(fp, m.S, m.f.cache + 1);
}

}  // namespace tv
