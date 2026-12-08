/*
    SPDX-License-Identifier: GPL-2.0-or-later

    Color Filter: a toggleable full-screen color matrix (monochrome, colorblind
    simulation, colorblind correction) with animated transitions.
    Modeled on KWin's built-in colorblindnesscorrection effect.
*/

#pragma once

#include <QDBusAbstractAdaptor>
#include <QTimer>

#include <unordered_set>

#include "effect/offscreeneffect.h"
#include "effect/timeline.h"
#include "opengl/glshader.h"

#include "matrices.h"

namespace KWin
{

class ColorFilterEffect : public OffscreenEffect
{
    Q_OBJECT

public:
    ColorFilterEffect();
    ~ColorFilterEffect() override;

    static bool supported();

    bool isActive() const override;
    bool provides(Feature f) override;
    void reconfigure(ReconfigureFlags flags) override;
    int requestedEffectChainPosition() const override;
    void prePaintScreen(ScreenPrePaintData &data) override;
    void postPaintScreen() override;
    bool drawWindow(const RenderTarget &renderTarget,
                    const RenderViewport &viewport,
                    EffectWindow *w,
                    int mask,
                    const Region &logicalRegion,
                    WindowPaintData &data) override;

    bool filterEnabled() const;
    int profile() const;
    double strength() const;
    bool animating() const;
    int redirectedWindowCount() const;
    QString currentMatrixString() const;
    QString targetMatrixString() const;

    void toggle();
    void setFilterEnabled(bool enabled);
    void setProfile(int profile, bool enable);
    void cycleProfile(int delta);
    void setStrength(double strength);
    void adjustStrength(double delta);

private:
    void slotWindowAdded(EffectWindow *w);
    void slotWindowDeleted(EffectWindow *w);
    void registerShortcuts();
    void readConfig();
    void writeState();
    void showOsd();
    ColorFilter::Mat3 target() const;
    void startTransition(std::chrono::milliseconds duration);
    void redirectAll();
    void unredirectAll();

    bool m_enabled = false;
    int m_profile = ColorFilter::Monochrome;
    float m_strength = 1.0f;
    std::chrono::milliseconds m_fadeDuration{400};
    bool m_showOsd = true;

    ColorFilter::Mat3 m_from = ColorFilter::Mat3::identity();
    ColorFilter::Mat3 m_to = ColorFilter::Mat3::identity();
    ColorFilter::Mat3 m_current = ColorFilter::Mat3::identity();
    TimeLine m_timeLine;
    bool m_animating = false;
    bool m_uniformDirty = true;

    std::unordered_set<EffectWindow *> m_windows;
    std::unique_ptr<GLShader> m_shader;
};

class ColorFilterDBusAdaptor : public QDBusAbstractAdaptor
{
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.kde.kwin.ColorFilter")
    Q_PROPERTY(bool enabled READ enabled)
    Q_PROPERTY(int profile READ profile)
    Q_PROPERTY(QString profileId READ profileId)
    Q_PROPERTY(QString profileName READ profileName)
    Q_PROPERTY(double strength READ strength)
    Q_PROPERTY(bool animating READ animating)
    Q_PROPERTY(int redirectedWindowCount READ redirectedWindowCount)
    Q_PROPERTY(QString pluginPath READ pluginPath)

public:
    explicit ColorFilterDBusAdaptor(ColorFilterEffect *effect);

    bool enabled() const;
    int profile() const;
    QString profileId() const;
    QString profileName() const;
    double strength() const;
    bool animating() const;
    int redirectedWindowCount() const;
    QString pluginPath() const;

public Q_SLOTS:
    void toggle();
    void setEnabled(bool enabled);
    void setProfile(int profile);
    bool setProfileById(const QString &id);
    void nextProfile();
    void previousProfile();
    void setStrength(double strength);
    void adjustStrength(double delta);
    QStringList profileIds() const;
    QString profileMatrix(int profile, double strength) const;
    QString currentMatrix() const;
    QString targetMatrix() const;

private:
    ColorFilterEffect *m_effect;
};

} // namespace KWin
