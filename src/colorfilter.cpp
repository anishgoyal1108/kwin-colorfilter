/*
    SPDX-License-Identifier: GPL-2.0-or-later
*/

#include "colorfilter.h"

#include "effect/effecthandler.h"
#include "opengl/glshadermanager.h"

#include "colorfilterconfig.h"

#include <KGlobalAccel>

#include <QAction>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QEasingCurve>
#include <QLoggingCategory>

#include <dlfcn.h>

Q_LOGGING_CATEGORY(KWIN_COLORFILTER, "kwin_effect_colorfilter", QtWarningMsg)

static void ensureResources()
{
    Q_INIT_RESOURCE(colorfilter);
}

namespace KWin
{

using namespace std::chrono_literals;
using namespace ColorFilter;

static const QString s_dbusPath = QStringLiteral("/ColorFilter");
static constexpr float s_strengthStep = 0.1f;
static constexpr auto s_strengthTween = 150ms;

static QString matrixString(const Mat3 &m)
{
    QStringList parts;
    for (float v : m.m) {
        parts << QString::number(v, 'f', 6);
    }
    return parts.join(QLatin1Char(' '));
}

ColorFilterEffect::ColorFilterEffect()
    : OffscreenEffect()
{
    ensureResources();
    ColorFilterConfig::instance(effects->config());

    m_shader = ShaderManager::instance()->generateShaderFromFile(ShaderTrait::MapTexture,
                                                                 QString(),
                                                                 QStringLiteral(":/effects/colorfilter/shaders/colorfilter.frag"));
    if (!m_shader) {
        qCCritical(KWIN_COLORFILTER) << "Failed to load the color filter shader";
    }

    m_timeLine.setEasingCurve(QEasingCurve::InOutCubic);

    connect(effects, &EffectsHandler::windowAdded, this, &ColorFilterEffect::slotWindowAdded);
    connect(effects, &EffectsHandler::windowDeleted, this, &ColorFilterEffect::slotWindowDeleted);

    registerShortcuts();

    new ColorFilterDBusAdaptor(this);
    QDBusConnection::sessionBus().registerObject(s_dbusPath, this, QDBusConnection::ExportAdaptors);

    readConfig();
    if (m_enabled) {
        // Fade in on startup / login when the filter was left on.
        startTransition(m_fadeDuration);
    }
}

ColorFilterEffect::~ColorFilterEffect()
{
    QDBusConnection::sessionBus().unregisterObject(s_dbusPath);
}

bool ColorFilterEffect::supported()
{
    return effects->isOpenGLCompositing();
}

void ColorFilterEffect::registerShortcuts()
{
    auto addAction = [this](const QString &name, const QString &text, const QList<QKeySequence> &keys, auto slot) {
        QAction *action = new QAction(this);
        action->setObjectName(name);
        action->setText(text);
        KGlobalAccel::self()->setGlobalShortcut(action, keys);
        connect(action, &QAction::triggered, this, slot);
    };

    addAction(QStringLiteral("ColorFilterToggle"), QStringLiteral("Color Filter: Toggle"),
              {QKeySequence(Qt::CTRL | Qt::META | Qt::Key_C)}, [this] {
                  toggle();
              });
    addAction(QStringLiteral("ColorFilterNextProfile"), QStringLiteral("Color Filter: Next Profile"),
              {QKeySequence(Qt::CTRL | Qt::META | Qt::Key_Period)}, [this] {
                  cycleProfile(1);
              });
    addAction(QStringLiteral("ColorFilterPreviousProfile"), QStringLiteral("Color Filter: Previous Profile"),
              {QKeySequence(Qt::CTRL | Qt::META | Qt::Key_Comma)}, [this] {
                  cycleProfile(-1);
              });
    addAction(QStringLiteral("ColorFilterStrengthUp"), QStringLiteral("Color Filter: Increase Strength"),
              {QKeySequence(Qt::CTRL | Qt::META | Qt::Key_Equal)}, [this] {
                  adjustStrength(s_strengthStep);
              });
    addAction(QStringLiteral("ColorFilterStrengthDown"), QStringLiteral("Color Filter: Decrease Strength"),
              {QKeySequence(Qt::CTRL | Qt::META | Qt::Key_Minus)}, [this] {
                  adjustStrength(-s_strengthStep);
              });

    for (int p = 0; p < ProfileCount; ++p) {
        addAction(QStringLiteral("ColorFilterProfile-%1").arg(QLatin1String(profileId(p))),
                  QStringLiteral("Color Filter: %1").arg(profileName(p)),
                  {}, [this, p] {
                      setProfile(p, true);
                  });
    }
}

void ColorFilterEffect::readConfig()
{
    ColorFilterConfig::self()->read();
    m_enabled = ColorFilterConfig::enabled();
    m_profile = std::clamp<int>(ColorFilterConfig::profile(), 0, ProfileCount - 1);
    m_strength = std::clamp<float>(ColorFilterConfig::strength(), 0.0f, 1.0f);
    m_fadeDuration = std::chrono::milliseconds(ColorFilterConfig::fadeDuration());
    m_showOsd = ColorFilterConfig::showOsd();
}

void ColorFilterEffect::writeState()
{
    ColorFilterConfig::setEnabled(m_enabled);
    ColorFilterConfig::setProfile(m_profile);
    ColorFilterConfig::setStrength(m_strength);
    ColorFilterConfig::self()->save();
}

void ColorFilterEffect::reconfigure(ReconfigureFlags flags)
{
    Q_UNUSED(flags)
    const Mat3 oldTarget = target();
    readConfig();
    if (target().m != oldTarget.m) {
        startTransition(m_fadeDuration);
    }
}

Mat3 ColorFilterEffect::target() const
{
    return m_enabled ? profileMatrix(m_profile, m_strength) : Mat3::identity();
}

void ColorFilterEffect::startTransition(std::chrono::milliseconds duration)
{
    m_from = m_current;
    m_to = target();

    if (!m_from.isIdentity() || !m_to.isIdentity()) {
        redirectAll();
    }

    // KWin only drives prePaintScreen() for active effects (i.e. with redirected windows),
    // so a transition with nothing to draw would never advance: finish it immediately.
    if (duration <= 0ms || m_from.m == m_to.m || m_windows.empty()) {
        m_current = m_to;
        m_animating = false;
        m_uniformDirty = true;
        if (m_to.isIdentity()) {
            unredirectAll();
        }
    } else {
        m_timeLine.reset();
        m_timeLine.setDuration(duration);
        m_animating = true;
    }
    effects->addRepaintFull();
}

void ColorFilterEffect::prePaintScreen(ScreenPrePaintData &data)
{
    if (m_animating) {
        m_timeLine.advance(data.view);
        m_current = lerp(m_from, m_to, float(m_timeLine.value()));
        m_uniformDirty = true;
    }
    effects->prePaintScreen(data);
}

void ColorFilterEffect::postPaintScreen()
{
    if (m_animating) {
        if (m_timeLine.done()) {
            m_animating = false;
            m_current = m_to;
            m_uniformDirty = true;
            if (m_to.isIdentity()) {
                unredirectAll();
            }
        }
        effects->addRepaintFull();
    }
    effects->postPaintScreen();
}

bool ColorFilterEffect::drawWindow(const RenderTarget &renderTarget,
                                   const RenderViewport &viewport,
                                   EffectWindow *w,
                                   int mask,
                                   const Region &logicalRegion,
                                   WindowPaintData &data)
{
    if (m_uniformDirty && m_shader) {
        ShaderBinder binder(m_shader.get());
        m_shader->setUniform("colorMatrix", m_current.toQMatrix());
        m_uniformDirty = false;
    }
    return OffscreenEffect::drawWindow(renderTarget, viewport, w, mask, logicalRegion, data);
}

void ColorFilterEffect::redirectAll()
{
    if (!m_shader) {
        return;
    }
    for (const auto windows = effects->stackingOrder(); EffectWindow *w : windows) {
        slotWindowAdded(w);
    }
    // A redirect only has to exist from now on; new windows are picked up in slotWindowAdded.
    m_uniformDirty = true;
}

void ColorFilterEffect::unredirectAll()
{
    for (EffectWindow *w : m_windows) {
        unredirect(w);
    }
    m_windows.clear();
}

void ColorFilterEffect::slotWindowAdded(EffectWindow *w)
{
    if (!m_shader || m_windows.contains(w)) {
        return;
    }
    // Only redirect while a non-identity state is shown or being animated to/from.
    if (m_current.isIdentity() && m_to.isIdentity() && !m_animating) {
        return;
    }
    redirect(w);
    setShader(w, m_shader.get());
    m_windows.insert(w);
}

void ColorFilterEffect::slotWindowDeleted(EffectWindow *w)
{
    m_windows.erase(w);
}

bool ColorFilterEffect::isActive() const
{
    return !m_windows.empty();
}

bool ColorFilterEffect::provides(Feature f)
{
    return f == Contrast;
}

int ColorFilterEffect::requestedEffectChainPosition() const
{
    // Same slot as the built-in colorblindness correction: late, after window transforms.
    return 98;
}

void ColorFilterEffect::showOsd()
{
    if (!m_showOsd) {
        return;
    }
    const QString text = m_enabled
        ? QStringLiteral("%1 · %2%").arg(profileName(m_profile)).arg(qRound(m_strength * 100))
        : QStringLiteral("Color filter off (%1)").arg(profileName(m_profile));
    QDBusMessage msg = QDBusMessage::createMethodCall(QStringLiteral("org.kde.plasmashell"),
                                                      QStringLiteral("/org/kde/osdService"),
                                                      QStringLiteral("org.kde.osdService"),
                                                      QStringLiteral("showText"));
    msg << QStringLiteral("color-management") << text;
    QDBusConnection::sessionBus().call(msg, QDBus::NoBlock);
}

bool ColorFilterEffect::filterEnabled() const
{
    return m_enabled;
}

int ColorFilterEffect::profile() const
{
    return m_profile;
}

double ColorFilterEffect::strength() const
{
    return m_strength;
}

bool ColorFilterEffect::animating() const
{
    return m_animating;
}

int ColorFilterEffect::redirectedWindowCount() const
{
    return int(m_windows.size());
}

QString ColorFilterEffect::currentMatrixString() const
{
    return matrixString(m_current);
}

QString ColorFilterEffect::targetMatrixString() const
{
    return matrixString(target());
}

void ColorFilterEffect::toggle()
{
    setFilterEnabled(!m_enabled);
}

void ColorFilterEffect::setFilterEnabled(bool enabled)
{
    if (m_enabled == enabled) {
        return;
    }
    m_enabled = enabled;
    writeState();
    startTransition(m_fadeDuration);
    showOsd();
}

void ColorFilterEffect::setProfile(int profile, bool enable)
{
    profile = std::clamp(profile, 0, ProfileCount - 1);
    if (profile == m_profile && (m_enabled || !enable)) {
        showOsd();
        return;
    }
    m_profile = profile;
    if (enable) {
        m_enabled = true;
    }
    writeState();
    startTransition(m_fadeDuration);
    showOsd();
}

void ColorFilterEffect::cycleProfile(int delta)
{
    const int next = ((m_profile + delta) % ProfileCount + ProfileCount) % ProfileCount;
    // Cycling while off only changes the selection; it does not turn the filter on.
    setProfile(next, false);
}

void ColorFilterEffect::setStrength(double strength)
{
    const float s = std::clamp<float>(float(strength), 0.0f, 1.0f);
    if (qFuzzyCompare(1.0f + s, 1.0f + m_strength)) {
        showOsd();
        return;
    }
    m_strength = s;
    writeState();
    if (m_enabled) {
        startTransition(s_strengthTween);
    }
    showOsd();
}

void ColorFilterEffect::adjustStrength(double delta)
{
    // Snap to the 10% grid so repeated steps stay clean.
    setStrength(std::round((m_strength + delta) * 100.0) / 100.0);
}

// --- D-Bus adaptor ---------------------------------------------------------

ColorFilterDBusAdaptor::ColorFilterDBusAdaptor(ColorFilterEffect *effect)
    : QDBusAbstractAdaptor(effect)
    , m_effect(effect)
{
}

bool ColorFilterDBusAdaptor::enabled() const
{
    return m_effect->filterEnabled();
}

int ColorFilterDBusAdaptor::profile() const
{
    return m_effect->profile();
}

QString ColorFilterDBusAdaptor::profileId() const
{
    return QLatin1String(ColorFilter::profileId(m_effect->profile()));
}

QString ColorFilterDBusAdaptor::profileName() const
{
    return ColorFilter::profileName(m_effect->profile());
}

double ColorFilterDBusAdaptor::strength() const
{
    return m_effect->strength();
}

bool ColorFilterDBusAdaptor::animating() const
{
    return m_effect->animating();
}

int ColorFilterDBusAdaptor::redirectedWindowCount() const
{
    return m_effect->redirectedWindowCount();
}

QString ColorFilterDBusAdaptor::pluginPath() const
{
    // The shared object this code was loaded from (lets tests prove which build is live).
    Dl_info info;
    if (dladdr(reinterpret_cast<void *>(&matrixString), &info) && info.dli_fname) {
        return QString::fromLocal8Bit(info.dli_fname);
    }
    return QString();
}

void ColorFilterDBusAdaptor::toggle()
{
    m_effect->toggle();
}

void ColorFilterDBusAdaptor::setEnabled(bool enabled)
{
    m_effect->setFilterEnabled(enabled);
}

void ColorFilterDBusAdaptor::setProfile(int profile)
{
    m_effect->setProfile(profile, false);
}

bool ColorFilterDBusAdaptor::setProfileById(const QString &id)
{
    for (int p = 0; p < ColorFilter::ProfileCount; ++p) {
        if (id == QLatin1String(ColorFilter::profileId(p))) {
            m_effect->setProfile(p, false);
            return true;
        }
    }
    return false;
}

void ColorFilterDBusAdaptor::nextProfile()
{
    m_effect->cycleProfile(1);
}

void ColorFilterDBusAdaptor::previousProfile()
{
    m_effect->cycleProfile(-1);
}

void ColorFilterDBusAdaptor::setStrength(double strength)
{
    m_effect->setStrength(strength);
}

void ColorFilterDBusAdaptor::adjustStrength(double delta)
{
    m_effect->adjustStrength(delta);
}

QStringList ColorFilterDBusAdaptor::profileIds() const
{
    QStringList ids;
    for (int p = 0; p < ColorFilter::ProfileCount; ++p) {
        ids << QLatin1String(ColorFilter::profileId(p));
    }
    return ids;
}

QString ColorFilterDBusAdaptor::profileMatrix(int profile, double strength) const
{
    return matrixString(ColorFilter::profileMatrix(profile, float(strength)));
}

QString ColorFilterDBusAdaptor::currentMatrix() const
{
    return m_effect->currentMatrixString();
}

QString ColorFilterDBusAdaptor::targetMatrix() const
{
    return m_effect->targetMatrixString();
}

} // namespace KWin

#include "moc_colorfilter.cpp"
