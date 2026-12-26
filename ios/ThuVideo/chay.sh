#!/bin/zsh
# Chạy bài thử trên iPad cắm dây: IPAD=<mã thiết bị> TEAM=<mã nhóm ký> ThuVideo/chay.sh <tên lần chạy> <bài>...
# Kết quả ở ../build/thu, nhật ký ở ../nhat-ky-dung.
: ${IPAD:?} ${TEAM:?}
cd "${0:A:h}/.." || exit 1
TAG=$1; shift; KQ=../build/thu/$TAG.xcresult; LOG=../nhat-ky-dung/thu-$TAG.log
[ -e $KQ ] && { echo "đã có $KQ"; exit 1; }
mkdir -p ../build/thu; : > $LOG
xcodebuild test -project Elumi.xcodeproj -scheme ThuVideo -destination platform=iOS,id=$IPAD -derivedDataPath ../build -jobs 1 \
  -allowProvisioningUpdates -collect-test-diagnostics never DEVELOPMENT_TEAM=$TEAM ${@/#/-only-testing:ThuVideo/ThuVideo/} \
  -resultBundlePath $KQ > $LOG 2>&1 &
XCODE=$!; DA=0
while kill -0 $XCODE 2>/dev/null; do  # bài thử nhờ mở Brave
  DONG=("${(@f)$(grep -E '^ +t = .*MAC mở Brave' $LOG)}"); DONG=(${DONG:#})
  if (( $#DONG > DA )); then
    DA=$((DA + 1)); TRANG=${DONG[$DA]##*MAC mở Brave}; TRANG=${TRANG// /}
    xcrun devicectl device process launch --device $IPAD ${TRANG:+--payload-url} ${TRANG:+$TRANG} com.brave.ios.browser > /dev/null 2>&1
  fi
  sleep 0.3
done
wait $XCODE
