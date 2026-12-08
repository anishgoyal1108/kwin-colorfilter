/*
    SPDX-License-Identifier: GPL-2.0-or-later
*/

#include "colorfilter.h"

namespace KWin
{

KWIN_EFFECT_FACTORY_SUPPORTED(ColorFilterEffect, "metadata.json", return ColorFilterEffect::supported();)

} // namespace KWin

#include "main.moc"
