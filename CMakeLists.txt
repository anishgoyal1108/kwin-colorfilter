cmake_minimum_required(VERSION 3.20)
project(kwin-colorfilter VERSION 1.0.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

set(QT_MIN_VERSION "6.10.0")
set(KF_MIN_VERSION "6.26.0")

find_package(ECM ${KF_MIN_VERSION} REQUIRED NO_MODULE)
list(APPEND CMAKE_MODULE_PATH ${ECM_MODULE_PATH})

include(KDEInstallDirs)
include(KDECMakeSettings)
include(KDECompilerSettings NO_POLICY_SCOPE)
include(ECMQtDeclareLoggingCategory)

find_package(Qt6 ${QT_MIN_VERSION} REQUIRED COMPONENTS Core Gui DBus Widgets)
find_package(KF6 ${KF_MIN_VERSION} REQUIRED COMPONENTS Config ConfigWidgets CoreAddons GlobalAccel KCMUtils)
find_package(KWin REQUIRED)

# --- effect -------------------------------------------------------------------
kcoreaddons_add_plugin(colorfilter INSTALL_NAMESPACE "kwin/effects/plugins")
target_sources(colorfilter PRIVATE
    src/main.cpp
    src/colorfilter.cpp
    src/colorfilter.qrc
)
kconfig_add_kcfg_files(colorfilter src/colorfilterconfig.kcfgc)
target_include_directories(colorfilter PRIVATE src)
target_link_libraries(colorfilter PRIVATE
    KWin::kwin
    Qt6::DBus
    KF6::ConfigGui
    KF6::GlobalAccel
)

# --- settings module (Desktop Effects -> Color Filter -> Configure) -----------
kcoreaddons_add_plugin(kwin_colorfilter_config INSTALL_NAMESPACE "kwin/effects/configs")
target_sources(kwin_colorfilter_config PRIVATE
    kcm/colorfilter_config.cpp
)
qt6_wrap_ui(colorfilter_ui_srcs kcm/colorfilter_config.ui)
target_sources(kwin_colorfilter_config PRIVATE ${colorfilter_ui_srcs})
kconfig_add_kcfg_files(kwin_colorfilter_config src/colorfilterconfig.kcfgc)
target_include_directories(kwin_colorfilter_config PRIVATE src kcm)
target_link_libraries(kwin_colorfilter_config PRIVATE
    Qt6::DBus
    Qt6::Widgets
    KF6::ConfigGui
    KF6::ConfigWidgets
    KF6::KCMUtils
)
