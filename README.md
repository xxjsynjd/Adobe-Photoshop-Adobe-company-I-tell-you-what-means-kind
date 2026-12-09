# Adobe公司你们给我听好了：你们那个"此Adobe应用程序未获授权，无法继续使用。"这个弹窗算什么鬼？知不知道这个世界上还有人玩Termux跟Python的？？？
我，沈诗淳，以及所有学PS的学员，不是你们想象的那样傻！我们不是为了来讨饭的！  
聪明的人来跟我走：
```bash
apt install gh python python-pip -y
cd Adobe-Photoshop-Adobe-company-I-tell-you-what-means-kind
gh repo clone xxjsynjd/Adobe-Photoshop-Adobe-company-I-tell-you-what-means-kind
find -name "*.whl" -exec pip install --force-reinstall {} \;
#或者：find -name "*.whl" | xargs pip instsll --force-reinstall
cp *.py $PREFIX/bin
```
你真以为事情就这么简单吗？不，事情还没完呢！
