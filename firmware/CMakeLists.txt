
# Pull in Raspberry Pi Pico SDK (must be before project)

# Initialise the Raspberry Pi Pico SDK
pico_sdk_init()

# Generate a version header with build timestamp
string(TIMESTAMP BUILD_TIMESTAMP "%Y-%m-%d %H:%M:%S")
configure_file(
    ${CMAKE_CURRENT_SOURCE_DIR}/version.h.in
    ${CMAKE_CURRENT_BINARY_DIR}/version.h
)

# Add executable. Default name is the project name, version 0.1

add_executable(miku2040
  mikuPixel.cpp
  NeoPixelBuffer.cpp
  PixelPioProgram.cpp
  ColourUtils.cpp
  DmaIrqManager.cpp
  deviceConfig.cpp
  scheduler.cpp
  sdHardwareConfig.c
  blockStorage.cpp
  MikuSignatureSmall.cpp
  NeoPixelController.cpp
  AnimationRunner.cpp
  animations/MarqueeAnimation.cpp
  animations/MikuSweepAnimation.cpp
#  animations/PatternSequenceAnimation.cpp
  animations/PixelMapperAnimation.cpp
  animations/PulsingMikuAnimation.cpp
#  animations/TrainAnimation.cpp
  animations/WelcomeAnimation.cpp
  animations/PixelStormAnimation.cpp
  animations/TreeMarqueeAnimation.cpp
  animations/TreeSpinAnimation.cpp
  animations/TreePolkaAnimation.cpp
  )

pico_set_program_name(miku2040 "miku2040")
pico_set_program_version(miku2040 "0.1")

# Add include directory for generated header
target_include_directories(miku2040 PRIVATE ${CMAKE_CURRENT_BINARY_DIR})

pico_enable_stdio_uart(miku2040 0)
pico_enable_stdio_usb(miku2040 1)

pico_generate_pio_header(miku2040 ${CMAKE_CURRENT_LIST_DIR}/neopixel.pio)

pico_add_extra_outputs(miku2040)

bootloader_build_combined(miku2040)

# Add the standard library to the build
target_link_libraries(
  miku2040
  
  pico_stdlib
  hardware_pwm
  hardware_pio
  hardware_dma
  pico_multicore
  pico_flash
  pico_rand
  pico_async_context_poll
  no-OS-FatFS-SD-SDIO-SPI-RPi-Pico
  )

# Add the standard include files to the build
target_include_directories(miku2040 PRIVATE
  ${CMAKE_CURRENT_LIST_DIR}
  ${CMAKE_CURRENT_LIST_DIR}/.. # for our common lwipopts or any other standard includes, if required
)



