#include "bundled_game.h"
#import <Foundation/Foundation.h>
#include <TargetConditionals.h>
#include <unistd.h>
#include "config.h"
#include "text_types.h"

std::string MASQPRO_GetApplicationSupportFolder() {
	@autoreleasepool {
		NSArray* folders = NSSearchPathForDirectoriesInDomains(NSApplicationSupportDirectory, NSUserDomainMask, YES);
		if([folders count] == 0)
			return {};
		return [[[folders objectAtIndex:0] stringByAppendingPathComponent:@"MASQPro"] fileSystemRepresentation];
	}
}

bool MASQPRO_InstallBundledGame(const std::string& folder) {
	@autoreleasepool {
		if(folder.empty())
			return false;
		NSFileManager* files = [NSFileManager defaultManager];
		NSString* source = [[[NSBundle mainBundle] resourcePath] stringByAppendingPathComponent:@"game"];
		NSString* target = [files stringWithFileSystemRepresentation:folder.data() length:folder.size()];
		NSString* version_file = [source stringByAppendingPathComponent:@"version.txt"];
		NSString* installed_file = [target stringByAppendingPathComponent:@"version.txt"];
		NSData* version = [NSData dataWithContentsOfFile:version_file];
		if(version == nil)
			return false;
		if([version isEqualToData:[NSData dataWithContentsOfFile:installed_file]])
			return true;
		if(![files createDirectoryAtPath:target withIntermediateDirectories:YES attributes:nil error:nil])
			return false;
		for(NSString* name in [files enumeratorAtPath:source]) {
			NSString* from = [source stringByAppendingPathComponent:name];
			NSString* to = [target stringByAppendingPathComponent:name];
			BOOL is_folder = NO;
			[files fileExistsAtPath:from isDirectory:&is_folder];
			if(is_folder) {
				if(![files createDirectoryAtPath:to withIntermediateDirectories:YES attributes:nil error:nil])
					return false;
				continue;
			}
			if([name isEqualToString:@"version.txt"])
				continue;
			if([files fileExistsAtPath:to]) {
				if([name isEqualToString:@"config/system.conf"] || [name isEqualToString:@"config/user_configs.json"])
					continue;
				[files removeItemAtPath:to error:nil];
			}
			if(![files copyItemAtPath:from toPath:to error:nil])
				return false;
		}
		// Last, so that an interrupted copy starts again.
		return [version writeToFile:installed_file atomically:YES];
	}
}

#if !TARGET_OS_IPHONE
std::string MASQPRO_GetUpdatedApp() {
	@autoreleasepool {
		const auto folder = MASQPRO_GetApplicationSupportFolder();
		if(folder.empty())
			return {};
		NSFileManager* files = [NSFileManager defaultManager];
		NSString* app = [[files stringWithFileSystemRepresentation:folder.data() length:folder.size()] stringByAppendingPathComponent:@UPDATED_APP];
		app = [app stringByStandardizingPath];
		if(![files isExecutableFileAtPath:[app stringByAppendingString:@UPDATED_APP_PROGRAM]])
			return {};
		NSDictionary* info = [NSDictionary dictionaryWithContentsOfFile:[app stringByAppendingPathComponent:@"Contents/Info.plist"]];
		NSString* version = [info objectForKey:@"CFBundleShortVersionString"];
		if(version == nil || [version compare:@MASQPRO_VERSION_STRING options:NSNumericSearch] != NSOrderedDescending)
			return {};
		return [app fileSystemRepresentation];
	}
}

void MASQPRO_StartUpdatedApp(char* argv[]) {
	const auto app = MASQPRO_GetUpdatedApp();
	if(app.empty())
		return;
	// If this is already that app, its Info.plist can still name another version than the program. Without this
	// check it would start itself again without end.
	@autoreleasepool {
		NSString* running = [[[NSBundle mainBundle] bundlePath] stringByResolvingSymlinksInPath];
		NSString* updated = [[NSString stringWithUTF8String:app.data()] stringByResolvingSymlinksInPath];
		if([running isEqualToString:updated])
			return;
	}
	const auto program = app + UPDATED_APP_PROGRAM;
	argv[0] = const_cast<char*>(program.data());
	execv(program.data(), argv);
}
#endif
