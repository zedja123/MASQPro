#include "bundled_game.h"
#import <Foundation/Foundation.h>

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
