Usage and configuration
=======================

The NAU Open edX extensions plugin is a plugin to extend edx-platform features.

Plugin Settings
===============

This is the list of settings that you can alter globally:

- **NAU_REGISTRATION_MODULE**
    Default: ``'nau_openedx_extensions.edxapp_wrapper.backends.registration_l_v1'``

    Defines the module's path to use as the backend for edx-platform registration module.

- **NAU_GRADES_MODULE**
    Default: ``'nau_openedx_extensions.edxapp_wrapper.backends.grades_h_v1'``

    Defines the module's path to use as the backend for edx-platform grades module.

- **NAU_SESSION_TOUCH_ENABLED**
    Default: ``True``

    Enables the Studio session keep-alive middleware (fccn/nau-technical#1036). See
    ``docs/session_refresh.rst``.

- **NAU_SESSION_TOUCH_INTERVAL_SECONDS**
    Default: ``600``

    How often, at most, the Studio session keep-alive middleware touches an active session.

- **NAU_THIRD_PARTY_AUTH_ERROR_MESSAGE**
    Default: not set; ``'nau_openedx_extensions.third_party_auth.error_messages.get_error_message'`` from the
    production settings

    The extension point that replaces the third party auth error messages with details from the request
    (fccn/nau-technical#839). Set it to ``null`` in the LMS configuration to turn it off. See
    ``docs/third_party_auth_error_messages.rst``.

- **NAU_THIRD_PARTY_AUTH_MODULE**
    Default: ``'nau_openedx_extensions.edxapp_wrapper.backends.third_party_auth_t_v1'``

    Defines the module's path to use as the backend for edx-platform third party auth module.
