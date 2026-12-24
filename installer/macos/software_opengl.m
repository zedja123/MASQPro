// Only for test.sh. The Macs of GitHub have no graphics card, and MASQPro asks for one. Loaded with
// DYLD_INSERT_LIBRARIES, this removes that condition, so that macOS draws with the processor.
#import <AppKit/AppKit.h>
#import <objc/runtime.h>
#include <stdio.h>

static bool HasValue(NSOpenGLPixelFormatAttribute attribute) {
	switch(attribute) {
	case NSOpenGLPFAAuxBuffers:
	case NSOpenGLPFAColorSize:
	case NSOpenGLPFAAlphaSize:
	case NSOpenGLPFADepthSize:
	case NSOpenGLPFAStencilSize:
	case NSOpenGLPFAAccumSize:
	case NSOpenGLPFASampleBuffers:
	case NSOpenGLPFASamples:
	case NSOpenGLPFARendererID:
	case NSOpenGLPFAScreenMask:
	case NSOpenGLPFAOpenGLProfile:
		return true;
	}
	return false;
}

@implementation NSOpenGLPixelFormat (SoftwareOpenGL)
- (instancetype)software_initWithAttributes:(const NSOpenGLPixelFormatAttribute*)attributes {
	NSOpenGLPixelFormatAttribute others[64] = {};
	int count = 0;
	while(*attributes && count < 60) {
		const NSOpenGLPixelFormatAttribute attribute = *attributes++;
		if(attribute == NSOpenGLPFAAccelerated || attribute == NSOpenGLPFANoRecovery)
			continue;
		others[count++] = attribute;
		// The value can be 0, which is not the end of the list.
		if(HasValue(attribute))
			others[count++] = *attributes++;
	}
	NSOpenGLPixelFormat* format = [self software_initWithAttributes:others];
	fprintf(stderr, "Pixel format without a graphics card:");
	for(int i = 0; i < count; ++i)
		fprintf(stderr, " %u", others[i]);
	fprintf(stderr, " -> %s\n", format ? "found" : "none");
	return format;
}
+ (void)load {
	method_exchangeImplementations(class_getInstanceMethod(self, @selector(initWithAttributes:)),
								   class_getInstanceMethod(self, @selector(software_initWithAttributes:)));
}
@end
