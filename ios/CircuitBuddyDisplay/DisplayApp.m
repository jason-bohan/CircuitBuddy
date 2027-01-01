/* SPDX-License-Identifier: MPL-2.0 */
#import <UIKit/UIKit.h>
#include <math.h>
#include <time.h>
#import <CoreAudioKit/CoreAudioKit.h>
#import <CoreMIDI/CoreMIDI.h>
#import "DisplayFrame.h"
#import "LogicalScene.h"
#import "DisplayRequests.h"
#import "DisplayTiming.h"

@interface InstrumentScreen : UIView {
@public CBDisplayFrame frameData;
@public CBLogicalState logical;
@public BOOL song;
@public BOOL timingEnabled;
@public CBDisplayTiming timing;
}
@end

static CGFloat red(unsigned rgb) { return ((rgb >> 16) & 255) / 255.0; }
static CGFloat green(unsigned rgb) { return ((rgb >> 8) & 255) / 255.0; }
static CGFloat blue(unsigned rgb) { return (rgb & 255) / 255.0; }
static void fillBox(void *ctx,float x,float y,float w,float h,float r,unsigned rgb) {
    CGContextRef g = ctx;
    CGRect area = CGRectMake(x,y,w,h);
    CGContextSetRGBFillColor(g,red(rgb),green(rgb),blue(rgb),1);
    r = MIN(r,MIN(w,h)/2);
    if (r <= 0) { CGContextFillRect(g,area); return; }
    CGPathRef path = CGPathCreateWithRoundedRect(area,r,r,NULL);
    CGContextAddPath(g,path); CGContextFillPath(g); CGPathRelease(path);
}
static UIFont *screenFont(float size) {
    return [UIFont fontWithName:@"BarlowSemiCondensed-SemiBold" size:size]
        ?: [UIFont systemFontOfSize:size weight:UIFontWeightSemibold];
}
static float textWidth(void *ctx,float size,const char *text) {
    (void)ctx;
    NSString *s = [NSString stringWithUTF8String:text];
    return ceilf([s sizeWithAttributes:@{NSFontAttributeName:screenFont(size)}].width);
}
static void drawLabel(void *ctx,float x,float y,float w,float size,unsigned rgb,const char *text) {
    (void)ctx;
    NSString *s = [NSString stringWithUTF8String:text];
    UIFont *font = screenFont(size);
    UIColor *ink = [UIColor colorWithRed:red(rgb) green:green(rgb) blue:blue(rgb) alpha:1];
    [s drawWithRect:CGRectMake(x,y,w,font.lineHeight+2)
            options:NSStringDrawingUsesLineFragmentOrigin|NSStringDrawingTruncatesLastVisibleLine
         attributes:@{NSFontAttributeName:font,NSForegroundColorAttributeName:ink} context:nil];
}
static void drawArc(void *ctx,float x,float y,float r,float from,float to,unsigned rgb) {
    CGContextRef g = ctx;
    CGContextSetRGBStrokeColor(g,red(rgb),green(rgb),blue(rgb),1);
    CGContextSetLineWidth(g,3); CGContextSetLineCap(g,kCGLineCapRound);
    CGContextBeginPath(g); CGContextAddArc(g,x,y,r,from,to,0); CGContextStrokePath(g);
}

static void pointPath(CGContextRef g,const float *xy,unsigned count) {
    CGContextBeginPath(g); CGContextMoveToPoint(g,xy[0],xy[1]);
    for (unsigned i=1;i<count;i++) CGContextAddLineToPoint(g,xy[2*i],xy[2*i+1]);
}
static void fillPolygon(void *ctx,const float *xy,unsigned count,unsigned rgb) {
    CGContextRef g = ctx;
    CGContextSetRGBFillColor(g,red(rgb),green(rgb),blue(rgb),1);
    pointPath(g,xy,count);
    CGContextClosePath(g); CGContextFillPath(g);
}
static void strokeLine(void *ctx,const float *xy,unsigned count,float width,unsigned rgb) {
    CGContextRef g = ctx;
    CGContextSetRGBStrokeColor(g,red(rgb),green(rgb),blue(rgb),1);
    CGContextSetLineWidth(g,width);
    CGContextSetLineJoin(g,kCGLineJoinRound); CGContextSetLineCap(g,kCGLineCapRound);
    pointPath(g,xy,count); CGContextStrokePath(g);
}

static void drawBand(CGImageRef image, CGRect source, CGRect area, BOOL stretch) {
    CGImageRef band = CGImageCreateWithImageInRect(image, source);
    if (!band) return;
    if (!stretch) {
        CGFloat scale = MIN(area.size.width/source.size.width, area.size.height/source.size.height);
        CGFloat height = source.size.height * scale;
        area.origin.y += (area.size.height-height)/2;
        area.size = CGSizeMake(source.size.width * scale, height);
    }
    [[UIImage imageWithCGImage:band] drawInRect:area];
    CGImageRelease(band);
}

static double timingNow(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return t.tv_sec + t.tv_nsec * 1e-9;
}

@implementation InstrumentScreen
- (void)finishedTimedDraw:(double)drawStart end:(double)end {
    static const char *const names[] = {"page","scan","pads","playing"};
    CBTimingValues values = cb_timing_values(&logical,song);
    for (unsigned i=0; i<CB_TIME_FIELDS; i++) {
        if (timing.pending[i]) {
            CBDecodeTimes t = timing.times[i];
            NSLog(@"CBTiming %s=%d main_wait_ms=%.3f decode_ms=%.3f draw_wait_ms=%.3f draw_ms=%.3f receipt_to_draw_end_ms=%.3f superseded=%u",
                  names[i],values.value[i],1000*(t.decode_start-t.received),1000*(t.decode_end-t.decode_start),
                  1000*(drawStart-t.decode_end),1000*(end-drawStart),1000*(end-t.received),timing.superseded[i]);
        } else if (timing.superseded[i]) {
            NSLog(@"CBTiming %s superseded=%u",names[i],timing.superseded[i]);
        }
    }
    cb_timing_did_draw(&timing,values);
}
- (void)drawRect:(CGRect)rect {
    double drawStart = timingEnabled && logical.logical ? timingNow() : 0;
    [[UIColor blackColor] setFill]; UIRectFill(rect);
    if (logical.logical) {
        CGRect safe = UIEdgeInsetsInsetRect(self.bounds,self.safeAreaInsets);
        CGFloat scale = MIN(safe.size.width/CB_SCENE_W,safe.size.height/CB_SCENE_H);
        if (scale <= 0) return;
        CGContextRef g = UIGraphicsGetCurrentContext();
        CGContextSaveGState(g);
        CGContextTranslateCTM(g,CGRectGetMidX(safe)-CB_SCENE_W*scale/2,CGRectGetMidY(safe)-CB_SCENE_H*scale/2);
        CGContextScaleCTM(g,scale,scale);
        CBCanvas canvas = {g,fillBox,drawLabel,drawArc,fillPolygon,textWidth,strokeLine};
        cb_draw_scene(&canvas,&logical,song);
        CGContextRestoreGState(g);
        if (timingEnabled) [self finishedTimedDraw:drawStart end:timingNow()];
        return;
    }
    if (frameData.pixel_count != CB_SIDE*CB_SIDE) return;
    CGColorSpaceRef space = CGColorSpaceCreateDeviceRGB();
    CGContextRef bitmap = CGBitmapContextCreate(frameData.rgbx, CB_SIDE, CB_SIDE, 8, CB_SIDE*4,
        space, kCGImageAlphaNoneSkipLast | kCGBitmapByteOrder32Big);
    CGColorSpaceRelease(space);
    if (!bitmap) return;
    CGImageRef image = CGBitmapContextCreateImage(bitmap);
    CGContextRelease(bitmap);
    if (!image) return;
    CGContextSetInterpolationQuality(UIGraphicsGetCurrentContext(), kCGInterpolationNone);
    CGRect area = UIEdgeInsetsInsetRect(self.bounds,self.safeAreaInsets);
    CGFloat margin = MAX(8, area.size.height*0.035);
    area = CGRectInset(area, margin, margin);
    CGFloat x=CGRectGetMinX(area), y=CGRectGetMinY(area), w=area.size.width, h=area.size.height;
    CBDisplayLayout page = cb_display_layout(&frameData);
    if (page == CB_SQUARE || w <= h) {
        CGFloat side = MIN(w,h);
        drawBand(image,CGRectMake(0,0,240,240),CGRectMake(x+(w-side)/2,y+(h-side)/2,side,side),NO);
    } else {
        BOOL piano = page == CB_PIANO_ROLL;
        BOOL wave = page == CB_WAVEFORM || piano;
        CGFloat header = wave ? 54 : 80, foot = wave ? 202 : 157;
        CGFloat topHeight = wave ? h*0.24 : h*0.32, bottomHeight = wave ? h*0.15 : h*0.27;
        drawBand(image,CGRectMake(5,0,235,header),CGRectMake(x,y,w,topHeight),NO);
        drawBand(image,CGRectMake(piano?8:5,header,piano?224:231,foot-header),
                 CGRectMake(x,y+topHeight,w,h-topHeight-bottomHeight),YES);
        if (piano) {
            int step = cb_display_step(&frameData);
            if (step >= 0) {
                [[UIColor colorWithWhite:1 alpha:0.72] setFill];
                UIRectFillUsingBlendMode(CGRectMake(x+w*step/16,y+topHeight,2,h-topHeight-bottomHeight),kCGBlendModeNormal);
            }
            NSDictionary *labels = @{NSFontAttributeName:[UIFont monospacedDigitSystemFontOfSize:14 weight:UIFontWeightMedium],
                                     NSForegroundColorAttributeName:UIColor.lightGrayColor};
            [@"1" drawAtPoint:CGPointMake(x,y+h-bottomHeight+3) withAttributes:labels];
            [@"16" drawAtPoint:CGPointMake(x+w-[@"16" sizeWithAttributes:labels].width,y+h-bottomHeight+3) withAttributes:labels];
        } else {
            drawBand(image,CGRectMake(5,foot,235,240-foot),
                     CGRectMake(x,y+h-bottomHeight,w,bottomHeight),NO);
        }
    }
    CGImageRelease(image);
}
@end

static NSString *endpointName(MIDIEndpointRef endpoint) {
    CFStringRef s = NULL;
    if (!endpoint || MIDIObjectGetStringProperty(endpoint,kMIDIPropertyDisplayName,&s) != noErr) return @"";
    return CFBridgingRelease(s);
}

@interface DisplayController : UIViewController
@end
@implementation DisplayController {
    InstrumentScreen *_screen;
    UIButton *_action, *_songButton;
    MIDIClientRef _client;
    MIDIPortRef _input, _output;
    MIDIEndpointRef _source, _destination;
    MIDIEndpointRef _retryPeer;
    NSTimeInterval _retryAfter;
    NSUInteger _session, _ticks;
    NSTimer *_heartbeat;
    BOOL _ready;
    double _lastLogicalReceipt;
}
- (BOOL)prefersStatusBarHidden { return YES; }
- (BOOL)prefersHomeIndicatorAutoHidden { return YES; }
- (UIInterfaceOrientationMask)supportedInterfaceOrientations { return UIInterfaceOrientationMaskLandscape; }
- (void)viewDidLoad {
    [super viewDidLoad];
    _screen = [[InstrumentScreen alloc] initWithFrame:self.view.bounds];
    _screen->timingEnabled = [NSProcessInfo.processInfo.arguments containsObject:@"-CBDisplayTiming"];
    _screen.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    _screen.contentMode = UIViewContentModeRedraw;
    _screen.backgroundColor = UIColor.blackColor;
    [self.view addSubview:_screen];
    _action = [UIButton buttonWithType:UIButtonTypeSystem];
    [_action setTitle:@"Connect FM-1" forState:UIControlStateNormal];
    _action.tintColor = [UIColor colorWithRed:0.51 green:0.86 blue:0.75 alpha:1];
    _action.titleLabel.font = [UIFont preferredFontForTextStyle:UIFontTextStyleHeadline];
    [_action addTarget:self action:@selector(pair) forControlEvents:UIControlEventTouchUpInside];
    _action.translatesAutoresizingMaskIntoConstraints = NO;
    [self.view addSubview:_action];
    [NSLayoutConstraint activateConstraints:@[
        [_action.centerXAnchor constraintEqualToAnchor:self.view.centerXAnchor],
        [_action.centerYAnchor constraintEqualToAnchor:self.view.centerYAnchor],
        [_action.heightAnchor constraintGreaterThanOrEqualToConstant:44]]];
    [_screen addGestureRecognizer:[[UILongPressGestureRecognizer alloc] initWithTarget:self action:@selector(held:)]];
    _songButton = [UIButton buttonWithType:UIButtonTypeSystem];
    _songButton.hidden = YES;
    _songButton.tintColor = _action.tintColor;
    [_songButton addTarget:self action:@selector(toggleSong) forControlEvents:UIControlEventTouchUpInside];
    [self.view addSubview:_songButton];
}
- (void)viewDidLayoutSubviews {
    [super viewDidLayoutSubviews];
    CGRect safe = UIEdgeInsetsInsetRect(self.view.bounds,self.view.safeAreaInsets);
    CGFloat k = MIN(safe.size.width/CB_SCENE_W,safe.size.height/CB_SCENE_H);
    BOOL kit = _screen->logical.page==11 && !_screen->song;
    CGFloat buttonX = kit ? 210 : CB_SCENE_W-96;
    _songButton.frame = CGRectMake(CGRectGetMidX(safe)+(buttonX-CB_SCENE_W/2)*k,
        CGRectGetMidY(safe)-CB_SCENE_H*k/2,96*k,MAX(44,40*k));
}
- (void)toggleSong {
    _screen->timing = (CBDisplayTiming){0};
    _screen->song = !_screen->song;
    [self.view setNeedsLayout];
    [_songButton setTitle:_screen->song?@"Live":@"Song" forState:UIControlStateNormal];
    _songButton.accessibilityLabel = _screen->song?@"Follow the FM-1 display":@"Show song overview";
    [_screen setNeedsDisplay];
}
- (void)held:(UILongPressGestureRecognizer *)gesture {
    if (gesture.state == UIGestureRecognizerStateBegan) [self pair];
}
- (void)pair {
    if (!_heartbeat) { [self start]; if (!_heartbeat) return; }
    if (self.presentedViewController) return;
    CABTMIDICentralViewController *picker = [CABTMIDICentralViewController new];
    picker.navigationItem.rightBarButtonItem = [[UIBarButtonItem alloc]
        initWithBarButtonSystemItem:UIBarButtonSystemItemDone target:self action:@selector(done)];
    [self presentViewController:[[UINavigationController alloc] initWithRootViewController:picker]
                       animated:YES completion:nil];
}
- (void)done { [self dismissViewControllerAnimated:YES completion:nil]; }
- (void)resetPicture {
    _screen->timing = (CBDisplayTiming){0};
    _ready = NO;
    _lastLogicalReceipt = 0;
    _ticks = 0;
    memset(&_screen->frameData,0,sizeof _screen->frameData);
    cb_logical_reset(&_screen->logical);
    _screen->song = NO;
    _songButton.hidden = YES;
    [_songButton setTitle:@"Song" forState:UIControlStateNormal];
    _songButton.accessibilityLabel = @"Show song overview";
    [_screen setNeedsDisplay];
    _action.hidden = NO;
    UIApplication.sharedApplication.idleTimerDisabled = NO;
}
- (void)detach {
    ++_session;
    if (_source && _input) MIDIPortDisconnectSource(_input,_source);
    _source = _destination = 0;
    [self resetPicture];
    [_action setTitle:@"Connect FM-1" forState:UIControlStateNormal];
}
- (void)reconnect {
    _retryPeer = _source; _retryAfter = NSProcessInfo.processInfo.systemUptime + 5;
    [self detach];
    [_action setTitle:@"Reconnecting to FM-1…" forState:UIControlStateNormal];
}
- (void)receive:(NSData *)data session:(NSUInteger)session received:(double)received {
    if (!_source || session != _session) return;
    if (cb_display_feed_lost(_ready,_screen->logical.logical,_lastLogicalReceipt,timingNow())) {
        [self reconnect]; return;
    }
    BOOL wasKit = _screen->logical.page==11;
    double decodeStart = _screen->timingEnabled ? timingNow() : 0;
    unsigned changed = cb_logical_receive(&_screen->logical,data.bytes,data.length);
    if (changed && _screen->logical.logical && received > _lastLogicalReceipt)
        _lastLogicalReceipt = received;
    if (!_screen->logical.logical)
        changed |= cb_display_receive(&_screen->frameData,data.bytes,data.length);
    if (!changed) return;
    if (_screen->timingEnabled && _screen->logical.logical) {
        CBDecodeTimes times = {received,decodeStart,timingNow()};
        cb_timing_decoded(&_screen->timing,cb_timing_values(&_screen->logical,_screen->song),times);
    }
    if (wasKit != (_screen->logical.page==11)) [self.view setNeedsLayout];
    _songButton.hidden = !_screen->logical.logical;
    if (!_ready && (_screen->logical.logical || _screen->frameData.pixel_count == CB_SIDE*CB_SIDE)) {
        _ready = YES; _action.hidden = YES;
        UIApplication.sharedApplication.idleTimerDisabled = YES;
        if (self.presentedViewController) [self done];
    }
    if (_ready) [_screen setNeedsDisplay];
}
- (void)start {
    if (_heartbeat) return;
    __weak DisplayController *weakSelf = self;
    OSStatus status = MIDIClientCreate(CFSTR("CircuitBuddy Display"),NULL,NULL,&_client);
    if (status == noErr) status = MIDIInputPortCreateWithBlock(_client,CFSTR("Display in"),&_input,
        ^(const MIDIPacketList *packets, void *connection) {
            double received = timingNow();
            NSMutableData *bytes = [NSMutableData data];
            const MIDIPacket *p = &packets->packet[0];
            for (UInt32 i=0; i<packets->numPackets; i++, p=MIDIPacketNext(p))
                [bytes appendBytes:p->data length:p->length];
            dispatch_async(dispatch_get_main_queue(),^{ [weakSelf receive:bytes session:(NSUInteger)connection received:received]; });
        });
    if (status == noErr) status = MIDIOutputPortCreate(_client,CFSTR("Display request"),&_output);
    if (status != noErr) { [self stop]; [_action setTitle:@"MIDI unavailable · Retry" forState:UIControlStateNormal]; return; }
    _heartbeat = [NSTimer timerWithTimeInterval:1 repeats:YES block:^(NSTimer *timer){ [weakSelf tick]; }];
    [NSRunLoop.mainRunLoop addTimer:_heartbeat forMode:NSRunLoopCommonModes];
    [self tick];
}
- (void)tick {
    MIDIEndpointRef source = 0, destination = 0;
    for (ItemCount i=0; i<MIDIGetNumberOfSources(); i++) {
        MIDIEndpointRef candidate = MIDIGetSource(i);
        NSString *name = endpointName(candidate);
        if ([name rangeOfString:@"FM-1 [0-9a-f]{4}\\b" options:NSRegularExpressionSearch|NSCaseInsensitiveSearch].location == NSNotFound) continue;
        MIDIEntityRef entity = 0;
        if (MIDIEndpointGetEntity(candidate,&entity) || !entity) continue;
        MIDIEndpointRef peer = MIDIEntityGetDestination(entity,0);
        SInt32 offline = 0;
        MIDIObjectGetIntegerProperty(candidate,kMIDIPropertyOffline,&offline);
        if (!peer || offline) continue;
        if (!source || candidate == _source) { source = candidate; destination = peer; }
        if (candidate == _source) break;
    }
    if (source != _source || destination != _destination) {
        [self detach];
        if (source && source == _retryPeer && NSProcessInfo.processInfo.systemUptime < _retryAfter) {
            [_action setTitle:@"Reconnecting to FM-1…" forState:UIControlStateNormal];
            return;
        }
        if (source && MIDIPortConnectSource(_input,source,(void *)_session) == noErr) {
            _source = source; _destination = destination;
            [_action setTitle:@"Waiting for FM-1 display…" forState:UIControlStateNormal];
        }
    }
    if (!_destination) return;
    /* A quick app restart can join a live BLE subscription after its only HELLO.
       Close that session and let the firmware's 4.5 s lease expire before reopening. */
    if (cb_display_feed_lost(_ready,_screen->logical.logical,_lastLogicalReceipt,timingNow()) ||
        (!_ready && _ticks >= 4 && _screen->logical.updates && !_screen->logical.logical)) {
        [self reconnect]; return;
    }
    int request = cb_display_request(_ticks++,_screen->logical.logical,_ready);
    if (request < 0) return;
    Byte pixel[] = {0xf0,125,'F','S',(Byte)request,0xf7};
    const Byte *message = request == CB_LOGICAL_REQUEST ? cb_logical_request : pixel;
    MIDIPacketList list;
    MIDIPacketListAdd(&list,sizeof list,MIDIPacketListInit(&list),0,sizeof cb_logical_request,message);
    if (MIDISend(_output,_destination,&list) != noErr) { [self detach]; return; }
}
- (void)stop {
    [_heartbeat invalidate]; _heartbeat=nil;
    [self detach];
    if (_client) MIDIClientDispose(_client);
    _client = _input = _output = 0;
}
@end

@interface SceneDelegate : UIResponder <UIWindowSceneDelegate>
@property (strong,nonatomic) UIWindow *window;
@end
@implementation SceneDelegate
- (void)scene:(UIScene *)scene willConnectToSession:(UISceneSession *)session options:(UISceneConnectionOptions *)options {
    self.window = [[UIWindow alloc] initWithWindowScene:(UIWindowScene *)scene];
    self.window.rootViewController = [DisplayController new];
    [self.window makeKeyAndVisible];
}
- (void)sceneDidBecomeActive:(UIScene *)scene {
    DisplayController *controller = (DisplayController *)self.window.rootViewController;
    [controller loadViewIfNeeded]; [controller start];
}
- (void)sceneDidEnterBackground:(UIScene *)scene {
    [(DisplayController *)self.window.rootViewController stop];
}
@end
@interface AppDelegate : UIResponder <UIApplicationDelegate>
@end
@implementation AppDelegate
@end

int main(int argc, char *argv[]) {
    @autoreleasepool { return UIApplicationMain(argc,argv,nil,NSStringFromClass(AppDelegate.class)); }
}
