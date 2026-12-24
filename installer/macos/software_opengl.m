// Only for test.sh. The Macs of GitHub have no graphics card, and MASQPro asks for one. Loaded with
// DYLD_INSERT_LIBRARIES, this removes that condition, so that macOS draws with the processor.
#import <AppKit/AppKit.h>
#import <objc/runtime.h>

@implementation NSOpenGLPixelFormat (SoftwareOpenGL)
- (instancetype)software_initWithAttributes:(const NSOpenGLPixelFormatAttribute*)attributes {
	NSOpenGLPixelFormatAttribute others[64];
	int count = 0;
	for(; *attributes && count < 63; ++attributes) {
		if(*attributes != NSOpenGLPFAAccelerated && *attributes != NSOpenGLPFANoRecovery)
			others[count++] = *attributes;
	}
	others[count] = 0;
	return [self software_initWithAttributes:others];
}
+ (void)load {
	method_exchangeImplementations(class_getInstanceMethod(self, @selector(initWithAttributes:)),
								   class_getInstanceMethod(self, @selector(software_initWithAttributes:)));
}
@end
