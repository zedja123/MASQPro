#include "osx_menu.h"
#include <AvailabilityMacros.h>
#import <AppKit/AppKit.h>
#import <objc/runtime.h>

#if !defined(MAC_OS_X_VERSION_10_12) || MAC_OS_X_VERSION_MIN_REQUIRED < MAC_OS_X_VERSION_10_12
#define NSEventModifierFlagControl NSControlKeyMask
#define NSEventModifierFlagCommand NSCommandKeyMask
#endif

void (*toggleFullScreenCallback)(void) = NULL;

@interface EdoproHandler : NSObject
-(void)spawn;
-(void)toggle;
@end

@implementation EdoproHandler
-(void)spawn {
	const char* abspath = [[[NSBundle mainBundle] bundlePath] UTF8String];
	char command[256] = "open -n ";
	strcat(command, abspath);
	system(strcat(command, " --args -m"));
}

-(void)toggle {
	[NSApp activateIgnoringOtherApps:YES];
#if defined(__MAC_10_7) && defined(MAC_OS_X_VERSION_10_7) && MAC_OS_X_VERSION_MIN_REQUIRED >= MAC_OS_X_VERSION_10_7
	[[NSApp mainWindow] toggleFullScreen:nil];
#endif
	toggleFullScreenCallback();
}
@end

EdoproHandler* handler;

static id (*originalInitWithDevice)(id, SEL, void*) = NULL;

static id InitWithDeviceAndKeep(id self, SEL command, void* device) {
	id delegate = originalInitWithDevice(self, command, device);
	if(delegate == nil)
		return nil;
	Ivar dockMenu = class_getInstanceVariable(object_getClass(delegate), "_dockMenu");
	if(dockMenu != NULL)
		[object_getIvar(delegate, dockMenu) retain];
	return [delegate retain];
}

// Irrlicht autoreleases its application delegate and the Dock menu in it, and
// keeps no reference. Once AppKit drains its pool, the delegate returns a menu
// that no longer exists, and both EDOPRO_SetupMenuBar and a click on the Dock
// icon crash. One reference to each is kept here, for the whole program.
void EDOPRO_KeepIrrlichtDelegate() {
	if(originalInitWithDevice != NULL)
		return;
	Class delegateClass = objc_getClass("CIrrDelegateOSX");
	if(delegateClass == Nil)
		return;
	Method method = class_getInstanceMethod(delegateClass, sel_registerName("initWithDevice:"));
	if(method == NULL)
		return;
	originalInitWithDevice = (id (*)(id, SEL, void*))method_getImplementation(method);
	method_setImplementation(method, (IMP)InitWithDeviceAndKeep);
}

void EDOPRO_SetupMenuBar(void (*callback)(void)) {
	toggleFullScreenCallback = callback;
	@autoreleasepool {
		// Apparently in a newer version of Irrlicht's CIrrDeviceOSX.mm

		NSString* bundleName = @""; // Cannot actually set the main menu title at runtime
		NSMenu* systemMenuBar = [[[NSMenu alloc] initWithTitle:@"MainMenu"] autorelease];
		NSMenu* appMainMenu = [[[NSMenu alloc] initWithTitle:bundleName] autorelease];
		NSMenu* dockMenu = [[NSApp delegate] applicationDockMenu:NSApp];
		handler = [[EdoproHandler alloc] init];

		NSMenuItem* appMainMenuOpener = [systemMenuBar addItemWithTitle:bundleName action:nil keyEquivalent:@""];
		[systemMenuBar setSubmenu:appMainMenu forItem:appMainMenuOpener];

		NSMenuItem* newWindowItem = [appMainMenu addItemWithTitle:@"New Window" action:@selector(spawn) keyEquivalent:@"n"];
		[newWindowItem setTarget:handler];
		[newWindowItem setKeyEquivalentModifierMask:NSEventModifierFlagCommand];
		[dockMenu addItem:[newWindowItem copyWithZone:nil]];

		NSMenuItem* fullScreenItem = [appMainMenu addItemWithTitle:@"Toggle Full Screen" action:@selector(toggle) keyEquivalent:@"f"];
		[fullScreenItem setTarget:handler];
		[fullScreenItem setKeyEquivalentModifierMask:NSEventModifierFlagControl+NSEventModifierFlagCommand];
		[dockMenu addItem:[fullScreenItem copyWithZone:nil]];

#if defined(__MAC_10_7) && defined(MAC_OS_X_VERSION_10_7) && MAC_OS_X_VERSION_MIN_REQUIRED >= MAC_OS_X_VERSION_10_7
		NSWindowCollectionBehavior newBehavior = [[NSApp mainWindow] collectionBehavior];
		newBehavior |= NSWindowCollectionBehaviorFullScreenPrimary;
		[[NSApp mainWindow] setCollectionBehavior:newBehavior];
#endif

		NSMenuItem* quitItem = [appMainMenu addItemWithTitle:@"Quit" action:@selector(terminate:) keyEquivalent:@"q"];
		[quitItem setKeyEquivalentModifierMask:NSEventModifierFlagCommand];

		[NSApp setMainMenu:systemMenuBar];
	}
}

void EDOPRO_ToggleFullScreen() {
	[handler toggle];
}

std::string EDOPRO_GetWindowRect(void* _window) {
	NSWindow* Window = (NSWindow*)_window;
	NSString* str = NSStringFromRect(Window.frame);
	return [str UTF8String];
}

void EDOPRO_SetWindowRect(void* _window, const char* rect_string) {
	NSWindow* Window = (NSWindow*)_window;
	NSString* str = [NSString stringWithUTF8String : rect_string];
	NSRect frame = NSRectFromString(str);
	if(frame.size.width && frame.size.height)
		[Window setFrame : frame display : YES];
}
