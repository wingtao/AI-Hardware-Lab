package lab.vision

import android.Manifest.permission.RECORD_AUDIO
import android.app.Activity
import android.app.AlertDialog
import android.content.pm.PackageManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.WindowManager
import android.view.View
import android.widget.*
import okhttp3.*
import okio.ByteString
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.*
import java.util.concurrent.TimeUnit

internal fun validFolder(value:String)=value.matches(Regex("[\\p{L}\\p{N}_-]{1,24}"))
internal fun wantsMic(stage:String)=stage=="active" || stage=="control"

class MinutesActivity: Activity() {
    private val pairing by lazy { Pairing(this) }
    private val prefs by lazy { getSharedPreferences("vision_pa",MODE_PRIVATE) }
    private val http=OkHttpClient.Builder().followRedirects(false).pingInterval(10,TimeUnit.SECONDS).build()
    private val loop=Handler(Looper.getMainLooper())
    private var socket:WebSocket?=null
    private var voice:Voice?=null
    private var consent=false
    private var page=0
    private var query=""
    private var attempts=0
    private var stage="connecting"
    private lateinit var state:TextView
    private lateinit var main:LinearLayout
    private lateinit var actions:LinearLayout
    private lateinit var folder:EditText
    private lateinit var draft:TextView
    private lateinit var recent:TextView
    private var requested=false
    private fun dp(n:Int)=(n*resources.displayMetrics.density).toInt()

    private fun label(panel:LinearLayout,title:String,size:Float=16f)=TextView(this).apply {
        text=title; textSize=size; setTextColor(0xff183838.toInt())
        setPadding(0,dp(6),0,dp(8)); isSaveEnabled=false; panel.addView(this)
    }
    private fun button(panel:LinearLayout,title:String,click:()->Unit) {
        val b=Button(this).apply { text=title;setOnClickListener { click() } }
        if(panel===actions)panel.addView(b,LinearLayout.LayoutParams(0,-2,1f)) else panel.addView(b,-1,-2)
    }
    private fun field(title:String)=EditText(this).apply{
        hint=title;setSingleLine();isSaveEnabled=false
        importantForAutofill=View.IMPORTANT_FOR_AUTOFILL_NO
        main.addView(this,-1,-2)
    }

    override fun onCreate(bundle: Bundle?) {
        super.onCreate(bundle)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        val root=LinearLayout(this).apply {
            orientation=LinearLayout.VERTICAL;setPadding(dp(18),dp(38),dp(18),dp(32))
        }
        label(root,"工作纪要",25f)
        state=label(root,"连接私有归档…",17f)
        actions=LinearLayout(this)
        root.addView(actions,-1,-2)
        main=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL }
        root.addView(ScrollView(this).apply { addView(main) },LinearLayout.LayoutParams(-1,0,1f))
        setContentView(root)
        consent=bundle==null && intent.getBooleanExtra("consent",false)
        intent.removeExtra("consent")
        loop.postDelayed({ connect() },if(consent) 700L else 0L)
    }

    override fun onPause() {
        super.onPause()
        if (!requested) {
            release()
            finish()
        }
    }
    override fun onDestroy() { release();super.onDestroy() }
    private fun mute() {
        runCatching { voice?.close() };voice=null
        window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
    }
    private fun release(){
        mute();loop.removeCallbacksAndMessages(null)
        socket?.cancel();socket=null
    }
    private fun fail(msg:String){
        release();consent=false
        state.text=msg
        actions.removeAllViews();main.removeAllViews()
        button(actions,"返回"){finish()}
    }
    private fun send(op:String,fields:JSONObject.()->Unit={}){
        if(socket?.send(JSONObject().put("op",op).apply(fields).toString())!=true)
            fail("连接已关闭，麦克风已停。请重新查看归档。")
    }
    private fun connect(){
        if(isFinishing || isDestroyed)return
        stage="connecting"
        val req=runCatching {
            val base=requireNotNull(pairing.address)
            val request=gatewayRequest(base,requireNotNull(pairing.read(base)),"live")
            require(request.url.isHttps)
            val key="device:"+request.url.host+":"+request.url.port
            val id=prefs.getString(key,null)?:UUID.randomUUID().toString().replace("-","").also {
                check(prefs.edit().putString(key,it).commit())
            }
            request.newBuilder().header("X-Vision-Device",id).header("X-Vision-PA","1")
                .header("X-Vision-Notes","1").build()
        }.getOrNull()?:return fail("请先在首页配对网关。")
        socket=http.newWebSocket(req,object:WebSocketListener(){
            override fun onMessage(webSocket:WebSocket,text:String){
                loop.post { if(socket===webSocket)runCatching { event(JSONObject(text)) }
                    .onFailure { fail("纪要协议异常，已停止。") } }
            }
            override fun onMessage(webSocket:WebSocket,bytes:ByteString){lost(webSocket)}
            override fun onClosing(webSocket:WebSocket,code:Int,reason:String){lost(webSocket)}
            override fun onFailure(webSocket:WebSocket,t:Throwable,response:Response?){lost(webSocket)}
            private fun lost(ws:WebSocket){loop.post{
                if(socket===ws){
                    if(stage=="connecting" && attempts++<3){ws.cancel();socket=null;loop.postDelayed({connect()},1000)}
                    else fail("连接中断，已停止。未归档草稿不保留。")
                }
            }}
        })
    }

    private fun begin(){
        val name=folder.text.toString().trim()
        if(!validFolder(name)){folder.error="请用 1 到 24 个汉字、字母、数字、短横线或下划线";return}
        if(checkSelfPermission(RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED){
            requested=true;requestPermissions(arrayOf(RECORD_AUDIO),3);return
        }
        prefs.edit().putString("folder",name).apply()
        state.text="正在连接转写服务…"
        actions.removeAllViews();main.removeAllViews()
        send("begin"){put("consent",true);put("folder",name)}
    }
    override fun onRequestPermissionsResult(code:Int,names:Array<out String>,results:IntArray){
        super.onRequestPermissionsResult(code,names,results)
        requested=false
        if(code==3 && results.firstOrNull()==PackageManager.PERMISSION_GRANTED && !isFinishing)begin()
        else fail("没有录音授权，旁听未开始。")
    }
    private fun home() {
        state.text="麦克风关闭 · 仅本人设备查看"
        actions.removeAllViews();main.removeAllViews()
        button(actions,"返回"){finish()}
        label(main,"仅在全员知情同意后旁听。音频送百炼转写，文字由 DeepSeek 整理。不开相机，不保存录音。仅纪要写入东京私有目录。请核对人名、日期和结论。")
        label(main,"归档目录")
        folder=field("目录名称").apply { setText(prefs.getString("folder","工作沟通")) }
        button(main,"全员已同意，开始旁听"){begin()}
        label(main,"说「暂停记录」「撤销记录」，或自然说「今天就聊到这里吧」。安静 45 秒自动结束。离开页面会丢弃未保存草稿。")
        val q=field("搜主题、内容或目录").apply{setText(query)}
        button(main,"查找纪要"){query=q.text.toString();search(0)}
        if(consent){consent=false;begin()}else search(page)
    }
    private fun search(offset:Int) {
        page=offset
        send("search"){put("query",query);put("offset",page)}
    }
    private fun capture(s:String){
        mute()
        val listen=wantsMic(s)
        if(!::draft.isInitialized){
            main.removeAllViews()
            label(main,"安静旁听 · 说「暂停记录」或「撤销记录」。离开即停。")
            recent=label(main,"等待发言…")
            draft=label(main,"正在整理…",18f)
        }
        state.setTextColor(if(listen)0xffa33720.toInt() else 0xff183838.toInt())
        state.text=when(s){
            "active" -> "● 麦克风开启 · 旁听中 · 静默 45 秒后保存"
            "control" -> "● 只听控制口令，请说「继续记录」"
            "retry" -> "保存失败 · 麦克风关闭，可重试"
            "finishing" -> "麦克风关闭 · 正在整理归档"
            else -> "麦克风关闭 · 已暂停"
        }
        actions.removeAllViews()
        fun op(name:String){
            mute();actions.removeAllViews();state.text="麦克风关闭 · 正在处理"
            send(name){put("consent",true)}
        }
        if(s=="active")button(actions,"暂停"){op("pause")}
        if(s=="paused"){
            button(actions,"继续"){op("resume")}
            button(actions,"语音控制"){op("control")}
        }
        if(s!="finishing"){
            if(s!="control")button(actions,if(s=="retry")"重试" else "结束"){op("finish")}
            button(actions,"撤销"){op("discard")}
        }
        if(listen){
            val ws=requireNotNull(socket)
            window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            voice=Voice(this)
            voice!!.start(ws,false,{loop.post {if(socket===ws)fail("麦克风中断，已停止。")}}, {})
        }
    }
    private fun entry(id:String,body:String){
        main.removeAllViews();actions.removeAllViews()
        button(actions,"全部纪要"){reopen()}
        if(body.isEmpty()){state.text="记录已删除";return}
        val editor=EditText(this).apply{
            setText(body); isSaveEnabled=false;importantForAutofill=View.IMPORTANT_FOR_AUTOFILL_NO
            setTextSize(17f);main.addView(this,-1,-2)
        }
        button(main,"保存更正"){send("edit"){put("id",id);put("body",editor.text.toString())}}
        button(main,"永久删除"){
            AlertDialog.Builder(this).setMessage("删除这份纪要？").setNegativeButton("取消",null)
                .setPositiveButton("删除"){_,_->send("delete"){put("id",id)}}.show()
        }
    }
    private fun reopen(){
        release();consent=false;page=0;attempts=0
        finish();startActivity(android.content.Intent(this,MinutesActivity::class.java))
    }
    private fun event(msg:JSONObject){
        val s=msg.getString("stage")
        stage=s
        when(s){
            "ready" -> home()
            "active","paused","control","finishing","retry" -> capture(s)
            "segment" -> recent.text="第 ${msg.getInt("count")} 段 · ${msg.getString("last")}"
            "draft" -> draft.text=msg.optString("body").ifEmpty { "尚未形成工作结论" }
            "list" -> {
                if(voice!=null || !::folder.isInitialized || folder.parent==null)return
                while(main.childCount>7)main.removeViewAt(7)
                val rows=msg.getJSONArray("items")
                for(i in 0 until rows.length()){
                    val r=rows.getJSONObject(i)
                    val day=SimpleDateFormat("MM-dd HH:mm",Locale.CHINA).format(Date(r.getLong("created")*1000))
                    button(main,"$day  ${r.getString("folder")} · ${r.getString("title").lineSequence().first()}"){
                        send("get"){put("id",r.getString("id"))}
                    }
                }
                if(page>0)button(main,"上一页"){search(page-10)}
                if(rows.length()==10)button(main,"下一页"){search(page+10)}
            }
            "saved","edited","entry" -> {
                mute();state.text=if(s=="entry")"麦克风关闭 · 私有纪要" else "已保存 · 麦克风关闭"
                entry(msg.getString("id"),msg.getString("body"))
            }
            "empty","discarded","deleted" -> {
                mute();actions.removeAllViews();main.removeAllViews()
                state.text=when(s){"deleted"->"已删除";"discarded"->"已撤销，未归档";else->"未形成工作纪要，未归档"}
                button(actions,"返回纪要"){reopen()}
            }
            "invalid" -> state.text="请检查内容，勿填写敏感信息"
            else -> fail("当前服务未接受纪要请求。")
        }
    }
}
