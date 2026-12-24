set(sources main.c policy.c)
if(NOT MINO_FACTORY)
    list(APPEND sources product.c)
else()
    list(APPEND sources ota.c stream.c)
endif()
idf_component_register(SRCS ${sources} INCLUDE_DIRS "."
    PRIV_REQUIRES app_update esp_app_format esp_http_client mbedtls esp_wifi esp_netif
                  esp_event nvs_flash bootloader_support esp_timer esp_system)
if(MINO_FACTORY)
    target_compile_definitions(${COMPONENT_LIB} PRIVATE MINO_FACTORY=1)
endif()
string(TIMESTAMP BUILD_EPOCH "%s" UTC)
target_compile_definitions(${COMPONENT_LIB} PRIVATE MINO_BUILD_TIME=${BUILD_EPOCH})