/*
    SPDX-License-Identifier: GPL-2.0-or-later
*/

#include "colorfilterconfig.h"
#include "ui_colorfilter_config.h"

#include <KCModule>
#include <KPluginFactory>

#include <QDBusConnection>
#include <QDBusMessage>

namespace KWin
{

class ColorFilterEffectConfig : public KCModule
{
    Q_OBJECT

public:
    ColorFilterEffectConfig(QObject *parent, const KPluginMetaData &data)
        : KCModule(parent, data)
    {
        m_ui.setupUi(widget());
        ColorFilterConfig::instance(QStringLiteral("kwinrc"));
        addConfig(ColorFilterConfig::self(), widget());
    }

    void save() override
    {
        KCModule::save();
        QDBusMessage msg = QDBusMessage::createMethodCall(QStringLiteral("org.kde.KWin"),
                                                          QStringLiteral("/Effects"),
                                                          QStringLiteral("org.kde.kwin.Effects"),
                                                          QStringLiteral("reconfigureEffect"));
        msg << QStringLiteral("colorfilter");
        QDBusConnection::sessionBus().call(msg, QDBus::NoBlock);
    }

private:
    Ui::ColorFilterEffectConfigForm m_ui;
};

} // namespace KWin

K_PLUGIN_CLASS(KWin::ColorFilterEffectConfig)

#include "colorfilter_config.moc"
