/*
    SPDX-License-Identifier: GPL-2.0-or-later

    Color matrices for every filter profile. Each profile reduces to one linear-light
    3x3 matrix, so transitions between any two states are plain matrix interpolation.
*/

#pragma once

#include <QMatrix3x3>
#include <QString>

#include <algorithm>
#include <array>
#include <cmath>

#include "machado_data.h"

namespace KWin::ColorFilter
{

enum Profile : int {
    Monochrome = 0,
    Sepia,
    Amber,
    DeuteranopiaSim,
    ProtanopiaSim,
    TritanopiaSim,
    DeuteranopiaCorrection,
    ProtanopiaCorrection,
    TritanopiaCorrection,
    ProfileCount,
};

// Row-major 3x3 matrix.
struct Mat3 {
    std::array<float, 9> m{};

    static Mat3 identity()
    {
        return Mat3{{1, 0, 0, 0, 1, 0, 0, 0, 1}};
    }
    float operator()(int r, int c) const
    {
        return m[r * 3 + c];
    }
    float &operator()(int r, int c)
    {
        return m[r * 3 + c];
    }
    Mat3 operator*(const Mat3 &o) const
    {
        Mat3 out;
        for (int r = 0; r < 3; ++r) {
            for (int c = 0; c < 3; ++c) {
                float sum = 0;
                for (int k = 0; k < 3; ++k) {
                    sum += (*this)(r, k) * o(k, c);
                }
                out(r, c) = sum;
            }
        }
        return out;
    }
    bool isIdentity(float eps = 1e-5f) const
    {
        const Mat3 id = identity();
        for (int i = 0; i < 9; ++i) {
            if (std::abs(m[i] - id.m[i]) > eps) {
                return false;
            }
        }
        return true;
    }
    QMatrix3x3 toQMatrix() const
    {
        QMatrix3x3 q;
        for (int r = 0; r < 3; ++r) {
            for (int c = 0; c < 3; ++c) {
                q(r, c) = (*this)(r, c);
            }
        }
        return q;
    }
};

inline Mat3 lerp(const Mat3 &a, const Mat3 &b, float t)
{
    Mat3 out;
    for (int i = 0; i < 9; ++i) {
        out.m[i] = a.m[i] + (b.m[i] - a.m[i]) * t;
    }
    return out;
}

inline const char *profileId(int profile)
{
    static constexpr const char *ids[ProfileCount] = {
        "monochrome",
        "sepia",
        "amber",
        "deuteranopia",
        "protanopia",
        "tritanopia",
        "deuteranopia-correction",
        "protanopia-correction",
        "tritanopia-correction",
    };
    return ids[std::clamp(profile, 0, ProfileCount - 1)];
}

inline QString profileName(int profile)
{
    static const QString names[ProfileCount] = {
        QStringLiteral("Monochrome"),
        QStringLiteral("Sepia"),
        QStringLiteral("Amber monochrome"),
        QStringLiteral("Deuteranopia (simulated)"),
        QStringLiteral("Protanopia (simulated)"),
        QStringLiteral("Tritanopia (simulated)"),
        QStringLiteral("Deuteranopia correction"),
        QStringLiteral("Protanopia correction"),
        QStringLiteral("Tritanopia correction"),
    };
    return names[std::clamp(profile, 0, ProfileCount - 1)];
}

// Machado 2009: interpolate the published 0.1-step severity table.
inline Mat3 machado(const float (&table)[11][9], float severity)
{
    const float s = std::clamp(severity, 0.0f, 1.0f) * 10.0f;
    const int lo = std::min(int(std::floor(s)), 9);
    const float t = s - lo;
    Mat3 a, b;
    std::copy(std::begin(table[lo]), std::end(table[lo]), a.m.begin());
    std::copy(std::begin(table[lo + 1]), std::end(table[lo + 1]), b.m.begin());
    return lerp(a, b, t);
}

// KWin's built-in colorblindnesscorrection shader (daltonize), folded into one matrix:
//   out = c + C * k * (c - E * D * S * c)  =>  M = I + k * C * (I - E*D*S)
inline Mat3 daltonize(int profile, float intensity)
{
    // srgbToLMS and errorMat from the upstream shader (GLSL column-major, transposed here).
    const Mat3 S{{17.8824f, 43.5161f, 4.11935f,
                  3.45565f, 27.1554f, 3.86714f,
                  0.0299566f, 0.184309f, 1.46709f}};
    const Mat3 E{{0.0809444479f, -0.130504409f, 0.116721066f,
                  -0.0102485335f, 0.0540193266f, -0.113614708f,
                  -0.000365296938f, -0.00412161469f, 0.693511405f}};
    Mat3 D;
    switch (profile) {
    case DeuteranopiaCorrection:
        D = Mat3{{1.0f, 0.0f, 0.0f,
                  0.494207f, 0.0f, 1.24827f,
                  0.0f, 0.0f, 1.0f}};
        break;
    case TritanopiaCorrection:
        D = Mat3{{1.0f, 0.0f, 0.0f,
                  0.0f, 1.0f, 0.0f,
                  -0.395913f, 0.801109f, 0.0f}};
        break;
    case ProtanopiaCorrection:
    default:
        D = Mat3{{0.0f, 2.02344f, -2.52581f,
                  0.0f, 1.0f, 0.0f,
                  0.0f, 0.0f, 1.0f}};
        break;
    }
    const Mat3 C{{0.0f, 0.0f, 0.0f,
                  0.7f, 1.0f, 0.0f,
                  0.7f, 0.0f, 1.0f}};

    const Mat3 eds = E * D * S;
    Mat3 diff;
    for (int i = 0; i < 9; ++i) {
        diff.m[i] = Mat3::identity().m[i] - eds.m[i];
    }
    const Mat3 corr = C * diff;
    Mat3 out = Mat3::identity();
    const float k = std::clamp(intensity, 0.0f, 1.0f);
    for (int i = 0; i < 9; ++i) {
        out.m[i] += k * corr.m[i];
    }
    return out;
}

// Luminance (Rec.709) re-emitted in a tint: out = Y * tint. The tint is given as an
// 8-bit display color and linearized with KWin's SDR transfer (gamma 2.2), so white
// lands exactly on that color and black stays black.
inline Mat3 tintedMono(int r8, int g8, int b8)
{
    const float tint[3] = {std::pow(r8 / 255.0f, 2.2f), std::pow(g8 / 255.0f, 2.2f), std::pow(b8 / 255.0f, 2.2f)};
    Mat3 out;
    for (int r = 0; r < 3; ++r) {
        out(r, 0) = 0.2126f * tint[r];
        out(r, 1) = 0.7152f * tint[r];
        out(r, 2) = 0.0722f * tint[r];
    }
    return out;
}

inline Mat3 profileMatrix(int profile, float strength)
{
    strength = std::clamp(strength, 0.0f, 1.0f);
    switch (profile) {
    case Monochrome:
        return lerp(Mat3::identity(), tintedMono(255, 255, 255), strength);
    case Sepia:
        return lerp(Mat3::identity(), tintedMono(255, 214, 150), strength);
    case Amber:
        // Classic amber phosphor (P3-ish, ~602 nm).
        return lerp(Mat3::identity(), tintedMono(255, 176, 0), strength);
    case DeuteranopiaSim:
        return machado(ColorFilterData::machado_deutan, strength);
    case ProtanopiaSim:
        return machado(ColorFilterData::machado_protan, strength);
    case TritanopiaSim:
        return machado(ColorFilterData::machado_tritan, strength);
    case DeuteranopiaCorrection:
    case ProtanopiaCorrection:
    case TritanopiaCorrection:
        return daltonize(profile, strength);
    default:
        return Mat3::identity();
    }
}

} // namespace KWin::ColorFilter
