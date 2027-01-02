package com.example.namufarm

import com.example.namufarm.ui.theme.NamuColors
import com.example.namufarm.ui.theme.NamuSystemBars
import com.example.namufarm.ui.theme.applyNamuWindow
import com.example.namufarm.ui.theme.namuTone
import android.content.Context
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.material3.Text
import androidx.compose.material3.Icon
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Park
import androidx.compose.ui.unit.dp
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.Job
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import com.example.namufarm.data.AppDatabase
import com.example.namufarm.data.SyncManager
import com.example.namufarm.data.remote.RetrofitClient
import com.example.namufarm.ui.ManagementModeScreen
import com.example.namufarm.ui.SellingModeScreen
import com.example.namufarm.viewmodel.ManagementViewModel
import com.example.namufarm.viewmodel.ManagementViewModelFactory
import kotlinx.coroutines.delay

class MainActivity : ComponentActivity() {

    private var quoteViewModel: com.example.namufarm.quotemode.InitialQuoteViewModel? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        NamuColors.load(this)
        applyNamuWindow(this)

        if (com.example.namufarm.data.DataMaintenance.active) {
            setContent { com.example.namufarm.ui.theme.NamuTheme {
                Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { Text("자료를 보존하는 중입니다. 잠시 기다려주세요.", color = NamuColors.text) }
            } }
            lifecycleScope.launch {
                com.example.namufarm.data.DataMaintenance.state.first { !it }
                if (!isFinishing && !isDestroyed) recreate()
            }
            return
        }

        // Complete or roll back an interrupted replacement before opening any database.
        com.example.namufarm.data.BackupRestoreJournal.recover(this)

        // 1. DB와 DAO 가져오기
        val database = AppDatabase.getDatabase(this)
        val dao = database.managementDao()

        // 2. 동기화 엔진(API 통신망) 생성 및 조립
        val credentials = com.example.namufarm.data.remote.MasterDeviceCredentials(this)
        val masterClient = com.example.namufarm.data.remote.OperationsMasterClient(credentials)
        val masterSync = com.example.namufarm.data.OperationsMasterSync(database, masterClient)
        val stockSync = com.example.namufarm.data.InventorySync(database, masterClient, masterSync, credentials, filesDir)
        val orderSync = com.example.namufarm.data.OrderSync(database, masterClient,
            getSharedPreferences("NamuFarmPrefs", Context.MODE_PRIVATE), masterClient::serviceInfo,
            { com.example.namufarm.quotation.AndroidQuoteWorkflowStore(this).records() },
            { record -> getSharedPreferences("initial_formal_quotes_v1", Context.MODE_PRIVATE).getString(
                record.request.requestId + ":" + com.example.namufarm.quotation.quoteWorkflowFingerprint(record.draft), null) })
        val syncManager = SyncManager(dao, masterSync, stockSync, orderSync)

        // 3. 공장에 dao와 syncManager 둘 다 넘겨주기!
        val factory = ManagementViewModelFactory(dao, syncManager)

        val viewModel = ViewModelProvider(this, factory)[ManagementViewModel::class.java]

        val quoteConnection = com.example.namufarm.quotemode.InitialQuoteConnection(
            com.example.namufarm.quotemode.InitialQuoteDatabase.get(this), masterClient,
            getSharedPreferences("NamuFarmPrefs", Context.MODE_PRIVATE),
            java.io.File(noBackupFilesDir, "quote_receive_v2.sqlite"))
        val quoteViewModel = ViewModelProvider(this,
            com.example.namufarm.quotemode.InitialQuoteViewModelFactory(quoteConnection, this))[
                com.example.namufarm.quotemode.InitialQuoteViewModel::class.java]
        this.quoteViewModel = quoteViewModel

        val inquiryRepository = com.example.namufarm.data.repository.CustomerInquiryRepository(
            com.example.namufarm.data.CustomerInquiryDatabase.get(this),
            com.example.namufarm.quotemode.CustomerInquiryConnection(masterClient))
        val inquiryViewModel = ViewModelProvider(this,
            com.example.namufarm.viewmodel.CustomerInquiryViewModelFactory(inquiryRepository))[
                com.example.namufarm.viewmodel.CustomerInquiryViewModel::class.java]
        com.example.namufarm.quotemode.CustomerInquiryCleanupWorker.schedule(this)

        val backupController = com.example.namufarm.data.DataBackupController(this,
            quiesce = {
                withContext(Dispatchers.IO) {
                    androidx.work.WorkManager.getInstance(this@MainActivity).cancelUniqueWork("initial-inquiry-disposal").result.get()
                }
                listOf(viewModel, quoteViewModel, inquiryViewModel).forEach {
                    it.viewModelScope.coroutineContext[Job]?.cancelAndJoin()
                }
                withContext(Dispatchers.Main) { viewModelStore.clear() }
            }, resumeUi = { if (!isFinishing && !isDestroyed) recreate() })

        setContent {
            NamuSystemBars()
            val navController = rememberNavController()

            NavHost(navController = navController, startDestination = "splash") {
                composable("splash") {
                    SplashScreen {
                        navController.navigate("modes") { popUpTo("splash") { inclusive = true } }
                    }
                }
                composable("modes") {
                    com.example.namufarm.quotemode.InitialAppModes(viewModel, quoteViewModel, inquiryViewModel, backupController)
                }
            }
        }
    }

    /** On launch and every return to the app: read only the server's change counter, then changed rows. */
    override fun onResume() {
        super.onResume()
        com.example.namufarm.phone.WebsiteCallService.resumeIfEnabled(this)
        com.example.namufarm.phone.LanDeliveryService.resumeIfEnabled(this)
        quoteViewModel?.checkForChanges()
    }
}

// 🌲 스플래시 화면 컴포넌트
@Composable
fun SplashScreen(onTimeout: () -> Unit) {
    LaunchedEffect(Unit) {
        delay(1500)
        onTimeout()
    }
    Box(
        modifier = Modifier.fillMaxSize().background(namuTone(0xFFE8F5E9)),
        contentAlignment = Alignment.Center
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Icon(Icons.Outlined.Park, null, Modifier.size(96.dp), tint = NamuColors.primary)
            Text("나무팜 NamuFarm", fontSize = 28.sp, fontWeight = FontWeight.ExtraBold, color = namuTone(0xFF2E7D32))
            Text("재고 및 견적 관리 시스템", fontSize = 14.sp, color = namuTone(0xFF388E3C))
        }
        // B안: 화면 맨 아래 회사 정보. 공식견적서 발행자 정보와 같은 값(설정 변경 시 함께 바뀜).
        val context = androidx.compose.ui.platform.LocalContext.current
        val issuer = remember(context) {
            runCatching { com.example.namufarm.quotation.QuoteIssuerSettings(context).load() }
                .getOrDefault(com.example.namufarm.quotation.QuoteIssuer())
        }
        Column(Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 40.dp),
            horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(2.dp)) {
            val owner = listOf(issuer.businessName.trim(),
                issuer.representative.trim().takeIf { it.isNotEmpty() }?.let { "대표 $it" }.orEmpty())
                .filter { it.isNotEmpty() }.joinToString(" · ")
            if (owner.isNotEmpty()) Text(owner, fontSize = 15.sp, fontWeight = FontWeight.Medium, color = namuTone(0xFF2E7D32))
            if (issuer.businessNumber.isNotBlank()) Text("사업자등록번호 ${issuer.businessNumber.trim()}",
                fontSize = 13.sp, color = namuTone(0xFF5E8B68))
        }
    }
}


