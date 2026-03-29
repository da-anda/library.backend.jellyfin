cmake_minimum_required(VERSION 3.16)
project(library.backend.jellyfin)

set(ADDON_INSTALL_DIR ${CMAKE_BINARY_DIR}/${CORE_BUILD_DIR}/addons/${PROJECT_NAME})

install(DIRECTORY ${CMAKE_SOURCE_DIR}/addons/${PROJECT_NAME}/
        DESTINATION ${ADDON_INSTALL_DIR}
        PATTERN "*.pyc" EXCLUDE
        PATTERN "__pycache__" EXCLUDE
        PATTERN "*.in" EXCLUDE)
