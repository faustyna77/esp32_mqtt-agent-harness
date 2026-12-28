idf_component_register(
    SRCS "main.c"
    INCLUDE_DIRS "." "../include"
    REQUIRES esp_wifi esp_event esp_netif nvs_flash esp_timer
             esp_driver_gpio esp_driver_ledc esp_adc mqtt cjson esp_http_server
             esp_driver_uart mbedtls esp_hw_support
)
