add_llvm_library(FileCheckLib
  SHARED
  PARTIAL_SOURCES_INTENDED
  FileCheckLib.cpp
  )
target_link_libraries(FileCheckLib PUBLIC LLVMFileCheck LLVMSupport)

add_llvm_utility(FileCheck
  FileCheck.cpp
  PARTIAL_SOURCES_INTENDED
  DEPENDS
  FileCheckLib
  )
target_link_libraries(FileCheck PRIVATE FileCheckLib)
