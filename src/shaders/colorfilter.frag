#version 140
// SPDX-License-Identifier: GPL-2.0-or-later
// One linear-light 3x3 color matrix, applied between KWin's color-management decode/encode.
#include "colormanagement.glsl"
#include "saturation.glsl"

uniform sampler2D sampler;
uniform vec4 modulation;
uniform mat3 colorMatrix;
in vec2 texcoord0;
out vec4 fragColor;

void main()
{
    vec4 tex = texture2D(sampler, texcoord0);
    tex = sourceEncodingToNitsInDestinationColorspace(tex);
    tex = adjustSaturation(tex);

    // Displays with a black level put black at luminanceOffset (not 0) in this space.
    // Apply the matrix relative to black so tints/simulations don't crush dark tones.
    float blackLevel = 0.0;
    if (destinationNamedTransferFunction == sRGB_EOTF || destinationNamedTransferFunction == linear_EOTF
        || destinationNamedTransferFunction == PQ_EOTF || destinationNamedTransferFunction == gamma22_EOTF) {
        blackLevel = destinationTransferFunctionParams.x;
    }
    vec3 black = vec3(blackLevel * tex.a); // premultiplied
    tex.rgb = max(colorMatrix * (tex.rgb - black) + black, vec3(0.0));

    tex *= modulation;
    fragColor = nitsToDestinationEncoding(tex);
}
